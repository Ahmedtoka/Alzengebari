<?php
declare(strict_types=1);

/** The dashboard: keeps a copy of the assistant's log and carries the user's changes back to it. */

const SESSION_DAYS = 30;
const KINDS = ['you', 'answer', 'action', 'approval', 'call', 'file', 'memory', 'reminder', 'laptop', 'panel', 'report', 'error', 'meeting', 'watch'];

final class Stop extends Exception
{
    public function __construct(public int $status, string $message)
    {
        parent::__construct($message);
    }
}

/** Database settings come from the nearest .env above this folder; nothing secret is in the code. */
function settings(): array
{
    if ($dsn = getenv('PANEL_DSN')) {
        return ['dsn' => $dsn, 'user' => null, 'pass' => null];
    }
    for ($d = dirname(__DIR__), $i = 0; $i < 4; $i++, $d = dirname($d)) {
        if (is_file("$d/.env")) {
            $e = [];
            foreach (file("$d/.env", FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) as $line) {
                if (preg_match('/^(DB_[A-Z]+)=(.*)$/', trim($line), $m)) {
                    $e[$m[1]] = trim($m[2], "\"' ");
                }
            }
            $host = $e['DB_HOST'] ?? 'localhost';
            $port = $e['DB_PORT'] ?? '3306';
            return ['dsn' => "mysql:host=$host;port=$port;dbname={$e['DB_DATABASE']};charset=utf8mb4",
                'user' => $e['DB_USERNAME'] ?? '', 'pass' => $e['DB_PASSWORD'] ?? ''];
        }
    }
    throw new RuntimeException('no database settings');
}

function db(): PDO
{
    static $db = null;
    if ($db) {
        return $db;
    }
    $s = settings();
    $db = new PDO($s['dsn'], $s['user'], $s['pass'], [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
        PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC, PDO::ATTR_EMULATE_PREPARES => false]);
    $my = $db->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql';
    $auto = $my ? 'BIGINT PRIMARY KEY AUTO_INCREMENT' : 'INTEGER PRIMARY KEY AUTOINCREMENT';
    $end = $my ? ' DEFAULT CHARSET=utf8mb4' : '';
    foreach ([
        "alz_log (id BIGINT PRIMARY KEY, ts BIGINT NOT NULL, kind VARCHAR(20) NOT NULL, title VARCHAR(400) NOT NULL, detail TEXT NOT NULL)",
        "alz_state (name VARCHAR(30) PRIMARY KEY, value MEDIUMTEXT NOT NULL)",
        "alz_commands (id $auto, body TEXT NOT NULL)",
        "alz_sessions (hash CHAR(64) PRIMARY KEY, expires BIGINT NOT NULL)",
        "alz_links (id CHAR(32) PRIMARY KEY, expires BIGINT NOT NULL)",
    ] as $t) {
        $db->exec("CREATE TABLE IF NOT EXISTS $t$end");
    }
    return $db;
}

function q(string $sql, array $args = []): PDOStatement
{
    $s = db()->prepare($sql);
    $s->execute($args);
    return $s;
}

function signed(string $message, string $signature): bool
{
    $key = base64_decode(trim((string) (getenv('PANEL_KEY') ?: file_get_contents(dirname(__DIR__) . '/public_key.txt'))), true);
    return strlen($signature) === SODIUM_CRYPTO_SIGN_BYTES && $key !== false && strlen($key) === SODIUM_CRYPTO_SIGN_PUBLICKEYBYTES
        && sodium_crypto_sign_verify_detached($signature, $message, $key);
}

function unb64(string $s): string
{
    return (string) base64_decode(strtr($s, '-_', '+/'), true);
}

function put_state(string $name, mixed $value): void
{
    q('DELETE FROM alz_state WHERE name = ?', [$name]);
    q('INSERT INTO alz_state VALUES (?, ?)', [$name, json_encode($value, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR)]);
}

function state(string $name): mixed
{
    $v = q('SELECT value FROM alz_state WHERE name = ?', [$name])->fetchColumn();
    return $v === false ? null : json_decode((string) $v, true);
}

/** The assistant's copy of its log and memory. Returns the changes made here that it has not taken yet. */
function sync(string $body, string $time, string $signature): array
{
    if (!ctype_digit($time) || abs(time() - (int) $time) > 300 || !signed("sync.$time.$body", (string) base64_decode($signature, true))) {
        throw new Stop(401, 'bad signature');
    }
    $in = json_decode($body, true, 32, JSON_THROW_ON_ERROR);
    $db = db();
    $db->beginTransaction();
    try {
        foreach ($in['log'] as $r) {
            if (!q('SELECT 1 FROM alz_log WHERE id = ?', [$r['id']])->fetchColumn()) {
                q('INSERT INTO alz_log VALUES (?, ?, ?, ?, ?)', [$r['id'], $r['ts'], $r['kind'], $r['title'], $r['detail']]);
            }
        }
        foreach (['facts', 'reminders', 'tasks', 'status'] as $name) {
            put_state($name, $in[$name]);
        }
        if (is_array($in['figures'] ?? null)) {
            put_state('figures', $in['figures']);
        }
        put_state('seen', time());
        q('DELETE FROM alz_commands WHERE id <= ?', [(int) $in['done']]);
        $db->commit();
    } catch (Throwable $e) {
        $db->rollBack();
        throw $e;
    }
    return ['commands' => waiting()];
}

function waiting(): array
{
    return array_map(fn($r) => ['id' => (int) $r['id']] + json_decode($r['body'], true),
        q('SELECT * FROM alz_commands ORDER BY id LIMIT 50')->fetchAll());
}

/** Takes a sign-in link from the assistant, once. Returns the session token. */
function login(string $token): string
{
    [$body, $sig] = explode('.', $token . '.', 3);
    $in = signed("login.$body", unb64($sig)) ? json_decode(unb64($body), true) : null;
    if (!is_array($in) || ($in['for'] ?? '') !== 'login' || ($in['exp'] ?? 0) < time() || !preg_match('/^[0-9a-f]{32}$/', $in['id'] ?? '')) {
        throw new Stop(403, 'link');
    }
    q('DELETE FROM alz_links WHERE expires < ?', [time()]);
    q('DELETE FROM alz_sessions WHERE expires < ?', [time()]);
    try {
        q('INSERT INTO alz_links VALUES (?, ?)', [$in['id'], $in['exp']]);
    } catch (PDOException) {
        throw new Stop(403, 'link');
    }
    $s = bin2hex(random_bytes(32));
    q('INSERT INTO alz_sessions VALUES (?, ?)', [hash('sha256', $s), time() + SESSION_DAYS * 86400]);
    return $s;
}

function signed_in(string $cookie): bool
{
    return $cookie !== '' && (bool) q('SELECT 1 FROM alz_sessions WHERE hash = ? AND expires > ?', [hash('sha256', $cookie), time()])->fetchColumn();
}

function read_log(array $in): array
{
    $sql = 'SELECT * FROM alz_log WHERE 1 = 1';
    $args = [];
    $kinds = array_values(array_intersect(KINDS, explode(',', (string) ($in['kinds'] ?? ''))));
    if ($kinds) {
        $sql .= ' AND kind IN (' . implode(',', array_fill(0, count($kinds), '?')) . ')';
        $args = $kinds;
    }
    foreach (array_slice(preg_split('/\s+/u', trim((string) ($in['q'] ?? '')), -1, PREG_SPLIT_NO_EMPTY) ?: [], 0, 8) as $w) {
        $like = '%' . strtr($w, ['!' => '!!', '%' => '!%', '_' => '!_']) . '%';
        $sql .= " AND (title LIKE ? ESCAPE '!' OR detail LIKE ? ESCAPE '!')";
        array_push($args, $like, $like);
    }
    foreach (['from' => '>=', 'to' => '<', 'before' => '<', 'after' => '>'] as $k => $op) {
        if (ctype_digit((string) ($in[$k] ?? ''))) {
            $sql .= ' AND ' . ($k === 'from' || $k === 'to' ? 'ts' : 'id') . " $op ?";
            $args[] = (int) $in[$k];
        }
    }
    $rows = q("$sql ORDER BY id DESC LIMIT 100", $args)->fetchAll();
    return array_map(fn($r) => ['id' => (int) $r['id'], 'ts' => (int) $r['ts']] + $r, $rows);
}

/** Queues one change. The assistant checks it again on its side. */
function command(array $in): array
{
    $types = ['ask' => ['text'], 'stop' => [], 'call' => ['text'], 'remember' => ['text'], 'forget' => ['target'],
        'remind' => ['at', 'text', 'how', 'repeat', 'hours'], 'cancel_reminder' => ['target'], 'cancel_task' => ['target'], 'setting' => ['key', 'value']];
    $type = $in['type'] ?? '';
    if (!is_string($type) || !isset($types[$type])) {
        throw new Stop(422, 'unknown');
    }
    $out = ['type' => $type];
    foreach ($types[$type] as $k) {
        $v = $in[$k] ?? '';
        if (!is_scalar($v) || mb_strlen((string) $v) > 4000) {
            throw new Stop(422, $k);
        }
        $out[$k] = $k === 'target' ? (int) $v : trim((string) $v);
    }
    if (($out['text'] ?? '') === '' && in_array($type, ['ask', 'remember', 'remind'], true)) {
        throw new Stop(422, 'text');
    }
    if ((int) q('SELECT COUNT(*) FROM alz_commands')->fetchColumn() >= 50) {
        throw new Stop(429, 'full');
    }
    q('INSERT INTO alz_commands (body) VALUES (?)', [json_encode($out, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR)]);
    return ['ok' => true];
}

function overview(): array
{
    return ['facts' => state('facts') ?? [], 'reminders' => state('reminders') ?? [], 'tasks' => state('tasks') ?? [],
        'status' => state('status'), 'figures' => state('figures') ?? [], 'seen' => state('seen'), 'now' => time(), 'waiting' => waiting()];
}
