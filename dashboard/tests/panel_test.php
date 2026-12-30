<?php
// Run: php tests/panel_test.php
declare(strict_types=1);
$pair = sodium_crypto_sign_keypair();
$secret = sodium_crypto_sign_secretkey($pair);
putenv('PANEL_DSN=sqlite::memory:');
putenv('PANEL_KEY=' . base64_encode(sodium_crypto_sign_publickey($pair)));
require dirname(__DIR__) . '/src/app.php';

$n = 0;
function ok(bool $c, string $what): void { global $n; $n++; if (!$c) { fwrite(STDERR, "FAILED: $what\n"); exit(1); } }
function refused(callable $f, int $status, string $what): void { try { $f(); } catch (Stop $e) { ok($e->status === $status, $what); return; } ok(false, $what); }
$url = fn(string $b) => rtrim(strtr(base64_encode($b), '+/', '-_'), '=');
$send = function (array $over = [], ?int $t = null, ?string $sig = null) use ($secret) {
    $body = json_encode($over + ['log' => [], 'facts' => [], 'reminders' => [], 'tasks' => [], 'status' => ['laptop' => true], 'done' => 0], JSON_UNESCAPED_UNICODE);
    $t = (string) ($t ?? time());
    return sync($body, $t, $sig ?? base64_encode(sodium_crypto_sign_detached("sync.$t.$body", $secret)));
};
$row = fn(int $id, string $kind, string $text) => ['id' => $id, 'ts' => $id * 1000, 'kind' => $kind, 'title' => 't', 'detail' => $text];

refused(fn() => $send([], null, base64_encode(str_repeat('x', 64))), 401, 'forged sync');
refused(fn() => $send([], null, 'junk'), 401, 'junk signature');
refused(fn() => $send([], time() - 400), 401, 'old sync');
$send(['log' => [$row(1, 'you', 'سعر 100% زيت'), $row(2, 'call', "a'b_c")], 'facts' => [['id' => 1, 'text' => 'x']]]);
$send(['log' => [$row(2, 'call', 'again'), $row(3, 'error', 'z')]]);
ok(count(read_log([])) === 3 && read_log([])[1]['detail'] === "a'b_c", 'rows are kept once');
ok(count(read_log(['q' => 'زيت 100%'])) === 1 && !read_log(['q' => '1_0']) && count(read_log(['q' => "'b_"])) === 1, 'search');
ok(count(read_log(['kinds' => "call,error,x' OR 1=1"])) === 2 && count(read_log(['after' => '2'])) === 1 && count(read_log(['before' => '2', 'from' => '1000'])) === 1, 'filters');

$send(['figures' => [['name' => 'a', 'about' => 'x', 'at' => '', 'rows' => [['d'], ['1']]]]]);
$send();
ok(overview()['figures'][0]['rows'][1][0] === '1', 'figures stay until newer ones come');

command(['type' => 'ask', 'text' => 'سلام', 'extra' => 1]);
command(['type' => 'forget', 'target' => '7']);
$c = $send()['commands'];
ok($c[0] === ['id' => 1, 'type' => 'ask', 'text' => 'سلام'] && $c[1]['target'] === 7, 'commands go out');
ok($send(['done' => 1])['commands'][0]['type'] === 'forget' && !$send(['done' => 2])['commands'], 'and are dropped when done');
refused(fn() => command(['type' => 'approve']), 422, 'unknown command');
refused(fn() => command(['type' => 'ask', 'text' => ' ']), 422, 'empty');
refused(fn() => command(['type' => 'ask', 'text' => ['a']]), 422, 'not text');
for ($i = 0; $i < 50; $i++) { command(['type' => 'stop']); }
refused(fn() => command(['type' => 'stop']), 429, 'full queue');

$link = function (array $in, string $purpose = 'login') use ($secret, $url) { $b = $url(json_encode($in)); return "$b." . $url(sodium_crypto_sign_detached("$purpose.$b", $secret)); };
$good = $link(['for' => 'login', 'exp' => time() + 60, 'id' => str_repeat('a', 32)]);
$s = login($good);
ok(signed_in($s) && !signed_in('') && !signed_in('x'), 'session');
refused(fn() => login($good), 403, 'link works once');
refused(fn() => login($link(['for' => 'login', 'exp' => time() - 1, 'id' => str_repeat('b', 32)])), 403, 'expired link');
refused(fn() => login($link(['for' => 'login', 'exp' => time() + 60, 'id' => str_repeat('c', 32)], 'sync')), 403, 'signature for something else');
refused(fn() => login(''), 403, 'no link');
q('UPDATE alz_sessions SET expires = 1');
ok(!signed_in($s), 'session ends');
echo "$n checks passed\n";
