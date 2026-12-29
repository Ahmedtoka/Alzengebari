<?php
declare(strict_types=1);
require dirname(__DIR__) . '/src/app.php';

ini_set('display_errors', '0');
header("Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'");
header('X-Content-Type-Options: nosniff');
header('Referrer-Policy: no-referrer');
header('X-Robots-Tag: noindex, nofollow');
header('Cache-Control: no-store');

const COOKIE = 'alz_session';
$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH) ?: '/';
$post = $_SERVER['REQUEST_METHOD'] === 'POST';

function json(mixed $data, int $status = 200): never
{
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
    exit;
}

function page(string $name): never
{
    header('Content-Type: text/html; charset=utf-8');
    readfile(dirname(__DIR__) . "/src/$name.html");
    exit;
}

function cookie(string $value, int $expires): void
{
    $https = ($_SERVER['HTTPS'] ?? '') === 'on' || ($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '') === 'https';
    setcookie(COOKIE, $value, ['expires' => $expires, 'path' => '/', 'httponly' => true, 'samesite' => 'Lax', 'secure' => $https]);
}

try {
    if ($path === '/api/sync' && $post) {
        json(sync((string) file_get_contents('php://input'), (string) ($_SERVER['HTTP_X_TIME'] ?? ''), (string) ($_SERVER['HTTP_X_SIGNATURE'] ?? '')));
    }
    if ($path === '/login') {
        cookie(login((string) ($_GET['t'] ?? '')), time() + SESSION_DAYS * 86400);
        header('Location: /', true, 303);
        exit;
    }
    $cookie = (string) ($_COOKIE[COOKIE] ?? '');
    if (!signed_in($cookie)) {
        if (str_starts_with($path, '/api/')) {
            json(['error' => 'signed out'], 401);
        }
        page('login');
    }
    if ($post) {
        // A page on another site cannot add this header without our permission.
        if (($_SERVER['HTTP_X_PANEL'] ?? '') !== '1') {
            throw new Stop(403, 'origin');
        }
        $in = json_decode((string) file_get_contents('php://input'), true) ?: [];
        if ($path === '/api/command') {
            json(command($in));
        }
        if ($path === '/api/logout') {
            q('DELETE FROM alz_sessions' . (empty($in['all']) ? ' WHERE hash = ?' : ''), empty($in['all']) ? [hash('sha256', $cookie)] : []);
            cookie('', 1);
            json(['ok' => true]);
        }
    } elseif ($path === '/api/overview') {
        json(overview());
    } elseif ($path === '/api/log') {
        json(read_log($_GET));
    } elseif ($path === '/') {
        page('app');
    }
    throw new Stop(404, 'not found');
} catch (Stop $e) {
    if ($path === '/login') {
        http_response_code(403);
        page('login');
    }
    json(['error' => $e->getMessage()], $e->status);
} catch (Throwable $e) {
    error_log('panel: ' . $e::class . ' ' . $e->getMessage());
    json(['error' => 'server'], 500);
}
