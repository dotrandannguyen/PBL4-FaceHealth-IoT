<?php
declare(strict_types=1);

require_once __DIR__ . '/../Controller/AuthController.php';
if (session_status() !== PHP_SESSION_ACTIVE) { session_start(); }
$auth = new AuthController();

$_SESSION = [];
http_response_code(200);
ob_start();
$auth->showLogin();
$anonymousHtml = (string)ob_get_clean();
if (http_response_code() !== 200 || !str_contains($anonymousHtml, 'id="login-title"')
    || str_contains($anonymousHtml, 'class="admin-sidebar"')
    || str_contains($anonymousHtml, 'Đăng xuất')) {
    throw new RuntimeException('Anonymous login page leaked admin navigation or failed to render.');
}

foreach ([true, false] as $isAdmin) {
    $_SESSION = ['user_id' => 9000000, 'is_admin' => $isAdmin];
    http_response_code(200);
    ob_start();
    $auth->showLogin();
    $body = (string)ob_get_clean();
    if (http_response_code() !== 302 || $body !== '') {
        throw new RuntimeException('Authenticated session rendered the login page instead of redirecting.');
    }
}
echo "PASS: anonymous login hides admin controls; authenticated sessions redirect away from /login.\n";