<?php
declare(strict_types=1);
$root = dirname(__DIR__);
$source = file_get_contents($root . '/Controller/DeviceApiController.php');
$methods = [
    'cameraTestUpload', 'faceTest', 'receiveHealthReading', 'healthTest', 'latestCameraTestImage',
    'latestCameraTestImageFromDatabase', 'cameraTestImageById', 'integrationTestIndex',
];
$failures = 0;
foreach ($methods as $method) {
    $start = strpos($source, 'public function ' . $method . '(): void');
    $next = strpos($source, 'public function ', $start + 1);
    $body = $start === false ? '' : substr($source, $start, ($next === false ? strlen($source) : $next) - $start);
    $ok = $start !== false && str_contains(substr($body, 0, 180), '$this->requireDeviceToken();');
    echo ($ok ? 'PASS' : 'FAIL') . ': ' . $method . ' requires device authentication' . PHP_EOL;
    $failures += $ok ? 0 : 1;
}
$router = file_get_contents($root . '/index.php');
$operationalStart = strpos($source, 'public function receiveHealthReading(): void');
$operationalEnd = strpos($source, 'public function healthTest(): void', $operationalStart);
$operational = $operationalStart === false ? '' : substr($source, $operationalStart, $operationalEnd - $operationalStart);
$checks = [
    [str_contains($router, "'/api/device/sensor'") && str_contains($router, "receiveHealthReading()"), 'operational sensor route is registered separately from test-only routes'],
    [str_contains($operational, 'new HealthBO()') && str_contains($operational, 'Database::assertFineTunedCloneConnection()') && !str_contains($operational, 'DeviceIntegrationTestBO'), 'operational health writes target the guarded health BO, not test storage'],
    [str_contains($router, "getenv('APP_ENV') === 'test'") && str_contains($router, "getenv('DEVICE_TEST_API_ENABLED') === '1'") && str_contains($router, 'DEVICE_TEST_ENDPOINT_DISABLED'), 'test-only device endpoints are closed in normal operation'],
];
$auth = substr($source, strpos($source, 'private function requireDeviceToken'));
$checks = array_merge($checks, [
    [str_contains($auth, 'hash_equals('), 'uses constant-time token comparison'],
    [str_contains($auth, 'DEVICE_API_NOT_CONFIGURED') && str_contains($auth, 'DEVICE_AUTH_REQUIRED'), 'fails closed without a provisioned token'],
    [!preg_match('/error_log\([^;]*DEVICE_API_TOKEN/i', $source), 'does not log device token'],
]);
foreach ($checks as [$ok, $label]) { echo ($ok ? 'PASS' : 'FAIL') . ': ' . $label . PHP_EOL; $failures += $ok ? 0 : 1; }
echo (count($methods)+count($checks)) . ' assertions; ' . $failures . ' failures.' . PHP_EOL;
exit($failures===0?0:1);
