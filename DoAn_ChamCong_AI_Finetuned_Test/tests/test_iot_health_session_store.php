<?php
declare(strict_types=1);
require_once __DIR__ . '/../Service/IoTHealthSessionStore.php';

function expect(bool $condition, string $message): void
{
    if (!$condition) throw new RuntimeException($message);
}

$dir = sys_get_temp_dir() . DIRECTORY_SEPARATOR . 'pbl4_iot_store_test_' . bin2hex(random_bytes(6));
$store = new IoTHealthSessionStore($dir);
$device = hash('sha256', 'device-a');
$other = hash('sha256', 'device-b');
try {
    $session = $store->issue(22, $device);
    expect((bool)preg_match('/^[a-f0-9]{32}$/D', $session), 'opaque session id');
    $calls = 0;
    $first = $store->recordOnce($session, $device, static function (int $employeeId) use (&$calls): int {
        expect($employeeId === 22, 'server-resolved employee id');
        $calls++;
        return 101;
    });
    expect(!$first['duplicate'] && $first['reading_id'] === 101, 'first write');
    $retry = $store->recordOnce($session, $device, static fn(): int => throw new RuntimeException('duplicate write'));
    expect($retry['duplicate'] && $retry['reading_id'] === 101 && $calls === 1, 'idempotent retry');
    $blocked = false;
    try { $store->recordOnce($session, $other, static fn(): int => 102); } catch (DomainException) { $blocked = true; }
    expect($blocked, 'device ownership');
    $aborted = $store->issue(23, $device);
    expect($store->abort($aborted, $device)['state'] === 'ABORTED', 'abort');
    $blocked = false;
    try { $store->recordOnce($aborted, $device, static fn(): int => 103); } catch (DomainException) { $blocked = true; }
    expect($blocked, 'aborted session cannot write');
    echo "PASS: identity binding, device ownership, one-write retry, abort.\n";
} finally {
    foreach (glob($dir . DIRECTORY_SEPARATOR . '*') ?: [] as $file) if (is_file($file)) unlink($file);
    if (is_dir($dir)) rmdir($dir);
}
