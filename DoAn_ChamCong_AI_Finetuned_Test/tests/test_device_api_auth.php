<?php
declare(strict_types=1);
$root = dirname(__DIR__);
$source = file_get_contents($root . '/Controller/DeviceApiController.php');
$methods = [
    'iotStart', 'iotBiometrics', 'iotAbort', 'cameraTestUpload', 'faceTest',
    'receiveHealthReading', 'latestCameraTestImage',
];
$failures = 0;
$methodBody = static function (string $method) use ($source): string {
    $start = strpos($source, 'public function ' . $method . '(): void');
    if ($start === false) return '';
    $next = strpos($source, 'public function ', $start + 1);
    return substr($source, $start, ($next === false ? strlen($source) : $next) - $start);
};
foreach ($methods as $method) {
    $body = $methodBody($method);
    $ok = $body !== '' && str_contains(substr($body, 0, 240), '$this->requireDeviceToken();');
    echo ($ok ? 'PASS' : 'FAIL') . ': ' . $method . ' requires device authentication' . PHP_EOL;
    $failures += $ok ? 0 : 1;
}
$router = file_get_contents($root . '/index.php');
$iotStart = $methodBody('iotStart');
$iotBiometrics = $methodBody('iotBiometrics');
$legacy = $methodBody('receiveHealthReading');
$checks = [
    [str_contains($router, "'/api/iot/start'") && str_contains($router, "'/api/iot/biometrics'") && str_contains($router, "'/api/iot/abort'") && str_contains($router, 'iotBiometrics()'), 'session-bound hardware API routes are registered'],
    [str_contains($iotStart, 'CLIENT_IDENTITY_FORBIDDEN') && str_contains($iotStart, 'startRecognitionSession()'), 'employee identity is resolved by AI, not client-supplied MaNV'],
    [str_contains($iotBiometrics, 'IoTHealthSessionStore') && str_contains($iotBiometrics, 'recordOnce(') && str_contains($iotBiometrics, 'new HealthBO()') && str_contains($iotBiometrics, 'Database::assertFineTunedCloneConnection()') && !str_contains($iotBiometrics, 'DeviceIntegrationTestBO'), 'health writes require a server-issued session and the clone guard'],
    [str_contains($router, "'/api/device/sensor'") && str_contains($legacy, 'RECOGNITION_SESSION_REQUIRED') && str_contains($legacy, '410') && !str_contains($legacy, 'HealthBO'), 'legacy direct-MaNV sensor API is registered but cannot write'],
    [str_contains($router, "getenv('APP_ENV') === 'test'") && str_contains($router, "getenv('DEVICE_TEST_API_ENABLED') === '1'") && str_contains($router, 'DEVICE_TEST_ENDPOINT_DISABLED'), 'test-only device endpoints are closed in normal operation'],
];
foreach (['healthTest', 'latestCameraTestImageFromDatabase', 'cameraTestImageById', 'integrationTestIndex'] as $retired) {
    $checks[] = [$methodBody($retired) === '' && !str_contains($router, '->' . $retired . '('), $retired . ' is not routed'];
}
$auth = substr($source, strpos($source, 'private function requireDeviceToken'));
$checks = array_merge($checks, [
    [str_contains($auth, 'hash_equals('), 'uses constant-time token comparison'],
    [str_contains($auth, 'DEVICE_API_NOT_CONFIGURED') && str_contains($auth, 'DEVICE_AUTH_REQUIRED'), 'fails closed without a provisioned token'],
    [!preg_match('/error_log\([^;]*DEVICE_API_TOKEN/i', $source), 'does not log device token'],
]);
foreach ($checks as [$ok, $label]) { echo ($ok ? 'PASS' : 'FAIL') . ': ' . $label . PHP_EOL; $failures += $ok ? 0 : 1; }
echo (count($methods) + count($checks)) . ' assertions; ' . $failures . ' failures.' . PHP_EOL;
exit($failures === 0 ? 0 : 1);