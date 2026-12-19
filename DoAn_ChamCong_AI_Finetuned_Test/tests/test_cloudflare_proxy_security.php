<?php
declare(strict_types=1);

$root = dirname(__DIR__);
require_once $root . '/Security/LocalRequestGuard.php';
require_once $root . '/Service/KioskModelPolicy.php';
require_once $root . '/Service/FaceDuplicateChecker.php';

$passed = 0;
$assert = static function (bool $condition, string $label) use (&$passed): void {
    if (!$condition) {
        fwrite(STDERR, "FAIL: {$label}\n");
        exit(1);
    }
    $passed++;
};

// 1. Direct loopback checks without proxy headers
foreach (['127.0.0.1', '::1', '::ffff:127.0.0.1'] as $addr) {
    $assert(LocalRequestGuard::isDirectLoopback(['REMOTE_ADDR' => $addr]), "direct loopback allowed for {$addr}");
    $assert(!LocalRequestGuard::isProxied(['REMOTE_ADDR' => $addr]), "direct loopback not proxied for {$addr}");
}

// 2. Non-loopback REMOTE_ADDR must fail direct loopback
foreach (['', '192.168.1.50', '10.0.0.5', '203.0.113.10'] as $addr) {
    $assert(!LocalRequestGuard::isDirectLoopback(['REMOTE_ADDR' => $addr]), "non-loopback rejected for {$addr}");
}

// 3. Every proxy header must reject loopback trust even when REMOTE_ADDR is 127.0.0.1
$proxyHeaders = [
    'HTTP_CF_RAY' => '999test-SGN',
    'HTTP_CF_CONNECTING_IP' => '203.0.113.99',
    'HTTP_CF_VISITOR' => '{"scheme":"https"}',
    'HTTP_CF_WORKER' => 'worker.example',
    'HTTP_X_FORWARDED_FOR' => '203.0.113.99',
    'HTTP_FORWARDED' => 'for=203.0.113.99;proto=https',
    'HTTP_X_REAL_IP' => '203.0.113.99',
];
foreach ($proxyHeaders as $header => $value) {
    $srv = ['REMOTE_ADDR' => '127.0.0.1', $header => $value];
    $assert(LocalRequestGuard::isProxied($srv), "proxy header detected: {$header}");
    $assert(!LocalRequestGuard::isDirectLoopback($srv), "direct loopback blocked by {$header}");
}

// 4. HTTPS detection for session cookie Secure flag
$assert(!LocalRequestGuard::isHttps(['REMOTE_ADDR' => '127.0.0.1']), 'plain local HTTP is not HTTPS');
$assert(LocalRequestGuard::isHttps(['REMOTE_ADDR' => '127.0.0.1', 'HTTPS' => 'on']), 'direct HTTPS detected');
$assert(!LocalRequestGuard::isHttps(['REMOTE_ADDR' => '127.0.0.1', 'HTTPS' => 'off']), 'HTTPS=off is not HTTPS');
$assert(
    LocalRequestGuard::isHttps(['REMOTE_ADDR' => '127.0.0.1', 'HTTP_X_FORWARDED_PROTO' => 'https']),
    'Cloudflare X-Forwarded-Proto=https from loopback detected'
);
$assert(
    LocalRequestGuard::isHttps(['REMOTE_ADDR' => '127.0.0.1', 'HTTP_CF_VISITOR' => '{"scheme":"https"}']),
    'Cloudflare CF-Visitor https from loopback detected'
);
$assert(
    !LocalRequestGuard::isHttps(['REMOTE_ADDR' => '203.0.113.10', 'HTTP_X_FORWARDED_PROTO' => 'https']),
    'spoofed X-Forwarded-Proto from non-loopback is ignored'
);

// 5. KioskModelPolicy rejects proxied loopback requests
foreach ([
    'KIOSK_AUTO_PILOT_ENABLED=1',
    'APP_DB_WRITES_ENABLED=1',
    'FACE_MODEL=finetuned',
    'MARIADB_HOST=127.0.0.1',
    'MARIADB_DATABASE=doan_chamcong_ai_finetuned_test',
    'MARIADB_USER=pbl4_finetuned_app',
    'PBL4_LOCAL_CAMERA_ATTENDANCE=1',
] as $setting) {
    putenv($setting);
}
$_SERVER = ['REMOTE_ADDR' => '127.0.0.1'];
$assert(KioskModelPolicy::allowsAutomaticAttendance(), 'KioskModelPolicy allows direct local opt-in');
$_SERVER = ['REMOTE_ADDR' => '127.0.0.1', 'HTTP_CF_RAY' => '999test-SGN'];
$assert(!KioskModelPolicy::allowsAutomaticAttendance(), 'KioskModelPolicy blocks Cloudflare proxied request');
$_SERVER = ['REMOTE_ADDR' => '127.0.0.1', 'HTTP_X_FORWARDED_FOR' => '203.0.113.99'];
$assert(!KioskModelPolicy::allowsAutomaticAttendance(), 'KioskModelPolicy blocks X-Forwarded-For request');

// 6. FaceDuplicateChecker local demo bypass rejects proxied loopback requests
putenv('APP_ENV=local');
putenv('AI1_DEMO_ALLOW_UNCHECKED_ENROLLMENT=1');
$assert(
    FaceDuplicateChecker::isLocalDemoBypassEnabled(['REMOTE_ADDR' => '127.0.0.1', 'HTTP_HOST' => '127.0.0.1:8081']),
    'FaceDuplicateChecker allows direct local demo bypass'
);
$assert(
    !FaceDuplicateChecker::isLocalDemoBypassEnabled([
        'REMOTE_ADDR' => '127.0.0.1',
        'HTTP_HOST' => '127.0.0.1:8081',
        'HTTP_CF_RAY' => '999test-SGN',
    ]),
    'FaceDuplicateChecker blocks local demo bypass when CF-Ray is present'
);

// 7. Static wiring assertions across all guarded entrypoints
$wiredFiles = [
    'Controller/AiController.php' => 'LocalRequestGuard::isDirectLoopback()',
    'Controller/KioskController.php' => 'LocalRequestGuard::isDirectLoopback()',
    'Controller/DeviceApiController.php' => 'LocalRequestGuard::isProxied()',
    'Service/KioskModelPolicy.php' => 'LocalRequestGuard::isDirectLoopback()',
    'Service/FaceDuplicateChecker.php' => 'LocalRequestGuard::isDirectLoopback()',
    'index.php' => 'LocalRequestGuard::isHttps()',
    'iot_api_router.php' => 'LocalRequestGuard::isProxied()',
];
foreach ($wiredFiles as $rel => $needle) {
    $src = file_get_contents($root . '/' . $rel);
    $assert(is_string($src) && str_contains($src, $needle), "{$rel} uses {$needle}");
}

$deviceSrc = (string)file_get_contents($root . '/Controller/DeviceApiController.php');
$pingStart = strpos($deviceSrc, 'public function ping(): void');
$pingSnippet = $pingStart !== false ? substr($deviceSrc, $pingStart, 180) : '';
$assert(str_contains($pingSnippet, '$this->requireLocalDeviceNetwork();'), 'DeviceApiController::ping enforces local network');

echo "PASS: {$passed} Cloudflare proxy security assertions passed.\n";
