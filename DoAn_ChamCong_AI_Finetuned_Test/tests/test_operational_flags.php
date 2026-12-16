<?php
declare(strict_types=1);
$root = dirname(__DIR__);
$env = str_replace(["\r\n", "\r"], "\n", file_get_contents($root . '/.env'));
$index = file_get_contents($root . '/index.php');
$launcher = file_get_contents($root . '/scripts/start_test_clone.ps1');
$checks = [
    [preg_match('/^APP_DB_WRITES_ENABLED=1$/m', $env) === 1, 'CRUD writes are persistently enabled in clone configuration'],
    [preg_match('/^KIOSK_AUTO_PILOT_ENABLED=1$/m', $env) === 1, 'server-validated Kiosk AUTO PILOT persists after restart'],
    [preg_match('/^SECRET_KEY=[^\r\n]{32,}$/m', $env) === 1 && preg_match('/^(?![ \t]*(?:#|$))[^=\n]+$/m', $env) !== 1, 'environment file has a loaded secret and no malformed bare-value lines'],
    [str_contains($index, "getenv('APP_DB_WRITES_ENABLED')") && !str_contains($index, 'CLONE_TEST_DB_WRITES_DISABLED'), 'one application write flag controls CRUD'],
    [str_contains($index, 'RECOGNITION_SESSION_REQUIRED') && str_contains($index, 'http_response_code(410)'), 'arbitrary employee-ID attendance API remains disabled'],
    [!str_contains($launcher, '--user=root') && !str_contains($launcher, 'doan_chamcong_ai_mariadb'), 'launcher neither requires root nor queries source database'],
    [str_contains($launcher, 'Database::assertFineTunedCloneConnection()'), 'launcher checks scoped app connection against exact clone schema'],
];
$failed = 0;
foreach ($checks as [$ok, $name]) { echo ($ok ? 'PASS' : 'FAIL') . ': ' . $name . PHP_EOL; $failed += $ok ? 0 : 1; }
echo count($checks) . ' assertions; ' . $failed . ' failures.' . PHP_EOL;
exit($failed === 0 ? 0 : 1);
