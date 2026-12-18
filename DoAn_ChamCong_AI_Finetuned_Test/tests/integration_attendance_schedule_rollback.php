<?php
declare(strict_types=1);

require_once dirname(__DIR__) . '/Service/Environment.php';
ProjectEnvironment::loadFile(dirname(__DIR__) . '/.env');
date_default_timezone_set('Asia/Ho_Chi_Minh');
require_once dirname(__DIR__) . '/Model/Database/Database.php';
require_once dirname(__DIR__) . '/Model/Database.php';
require_once dirname(__DIR__) . '/Service/AttendanceService.php';

$pdo = Database::getConnection();
$identity = $pdo->query('SELECT DATABASE() AS db, CURRENT_USER() AS account')->fetch(PDO::FETCH_ASSOC);
if (($identity['db'] ?? '') !== 'doan_chamcong_ai_finetuned_test'
    || !str_starts_with(strtolower((string)($identity['account'] ?? '')), 'pbl4_finetuned_app@')) {
    fwrite(STDERR, "BLOCKED: database identity is not the isolated Fine-tuned clone.\n");
    exit(2);
}
$engine = $pdo->query("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND LOWER(TABLE_NAME) IN ('chamcong','phancanhanvien','calamviec') AND ENGINE='InnoDB'")->fetchColumn();
if ((int)$engine !== 3) {
    fwrite(STDERR, "BLOCKED: required clone tables are not all transactional InnoDB.\n");
    exit(2);
}

$timezone = new DateTimeZone('Asia/Ho_Chi_Minh');
$now = new DateTimeImmutable('2099-12-03 00:00:00', $timezone);
$today = $now->format('Y-m-d');
$yesterday = $now->modify('-1 day')->format('Y-m-d');
$tomorrow = $now->modify('+1 day')->format('Y-m-d');
$active = Database::activeEmployeePredicate('NV', $pdo);
$employeeQuery = $pdo->prepare("SELECT NV.MaNV FROM NhanVien NV WHERE {$active}
    AND NOT EXISTS (SELECT 1 FROM ChamCong CC WHERE CC.MaNV=NV.MaNV AND DATE(CC.GioVao) IN (?, ?))
    AND NOT EXISTS (SELECT 1 FROM PhanCaNhanVien PCN WHERE PCN.MaNV=NV.MaNV AND PCN.NgayLamViec IN (?, ?, ?))
    ORDER BY NV.MaNV LIMIT 1");
$employeeQuery->execute([$today, $yesterday, $today, $yesterday, $tomorrow]);
$employeeId = (int)$employeeQuery->fetchColumn();
$deviceId = (int)$pdo->query('SELECT MaTB FROM ThietBi ORDER BY MaTB LIMIT 1')->fetchColumn();
if ($employeeId < 1 || $deviceId < 1) {
    fwrite(STDERR, "BLOCKED: clone lacks an eligible employee or device fixture.\n");
    exit(2);
}

$assert = static function (bool $condition, string $name) use (&$failed): void {
    if ($condition) { echo "PASS - {$name}\n"; return; }
    echo "FAIL - {$name}\n";
    $failed++;
};
$failed = 0;
$pdo->beginTransaction();
try {
    $makeShift = static function (string $name, string $start, string $end) use ($pdo): int {
        $statement = $pdo->prepare('INSERT INTO CaLamViec (TenCa, GioBatDau, GioKetThuc, TrangThai) VALUES (?, ?, ?, 1)');
        $statement->execute([$name, $start, $end]);
        return (int)$pdo->lastInsertId();
    };
    $assign = static function (int $shiftId, string $date) use ($pdo, $employeeId): void {
        $statement = $pdo->prepare('INSERT INTO PhanCaNhanVien (MaNV, MaCa, NgayLamViec) VALUES (?, ?, ?)');
        $statement->execute([$employeeId, $shiftId, $date]);
    };
    $readRecord = static function (string $date) use ($pdo, $employeeId): ?array {
        $statement = $pdo->prepare('SELECT MaCC, GioVao, GioRa, AnhVao, AnhRa FROM ChamCong WHERE MaNV=? AND DATE(GioVao)=? ORDER BY MaCC DESC LIMIT 1');
        $statement->execute([$employeeId, $date]);
        $row = $statement->fetch(PDO::FETCH_ASSOC);
        return $row === false ? null : $row;
    };
    $serviceAt = static fn(DateTimeImmutable $at, int $minimumCheckoutMinutes = 5): AttendanceService => new AttendanceService(null, $timezone, 15, static fn(): DateTimeImmutable => $at, $minimumCheckoutMinutes);

    $dayShift = $makeShift('Rollback regular shift ' . bin2hex(random_bytes(4)), '08:00:00', '17:00:00');
    $assign($dayShift, $today);
    $syntheticEvidence = "SYNTHETIC_ROLLBACK_FIXTURE\0";
    $beforeOpen = $serviceAt(new DateTimeImmutable($today . ' 00:08:30', $timezone))->process($employeeId, $deviceId, $syntheticEvidence);
    $assert(($beforeOpen['status'] ?? '') === 'error' && $readRecord($today) === null, '00:08:30 cannot check into 08:00 shift');
    $beforeOpen = $serviceAt(new DateTimeImmutable($today . ' 07:44:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence);
    $assert(($beforeOpen['status'] ?? '') === 'error' && $readRecord($today) === null, '07:44 is rejected before early window');
    $checkin = $serviceAt(new DateTimeImmutable($today . ' 07:45:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence);
    $row = $readRecord($today);
    $assert(($checkin['action'] ?? '') === 'checkin' && $row !== null && str_contains((string)$row['GioVao'], '07:45:00'), '07:45 check-in stores Vietnam local time');
    $assert(($row['AnhVao'] ?? null) === $syntheticEvidence, 'check-in evidence BLOB round-trips inside test transaction');
    $tooSoonCheckout = $serviceAt(new DateTimeImmutable($today . ' 07:45:10', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_OUT');
    $row = $readRecord($today);
    $assert(($tooSoonCheckout['status'] ?? '') === 'error' && $row !== null && $row['GioRa'] === null, 'a second scan seconds after check-in cannot auto-checkout');
    $checkout = $serviceAt(new DateTimeImmutable($today . ' 16:30:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_OUT');
    $row = $readRecord($today);
    $assert(($checkout['status'] ?? '') === 'error' && $row !== null && $row['GioRa'] === null, '16:30 cannot close an ongoing shift');
    $checkout = $serviceAt(new DateTimeImmutable($today . ' 17:00:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_OUT');
    $assert(($checkout['action'] ?? '') === 'checkout', 'Checkout at the scheduled end succeeds');
    $duplicate = $serviceAt(new DateTimeImmutable($today . ' 17:01:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_IN');
    $assert(($duplicate['action'] ?? '') === 'completed', 'third same-day punch is blocked after checkout');

    $lateShift = $makeShift('Rollback late shift ' . bin2hex(random_bytes(4)), '08:00:00', '17:00:00');
    $assign($lateShift, $tomorrow);
    $late = $serviceAt(new DateTimeImmutable($tomorrow . ' 08:10:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_IN');
    $assert(($late['action'] ?? '') === 'checkin', '08:10 late-but-valid check-in is accepted within configured window');
    $lateRow = $readRecord($tomorrow);
    $assert($lateRow !== null && str_contains((string)$lateRow['GioVao'], '08:10:00'), '08:10 timestamp is stored exactly in Vietnam local time');

    $dayAfter = $now->modify('+2 days')->format('Y-m-d');
    $invalidShift = $makeShift('Rollback invalid legacy shift ' . bin2hex(random_bytes(4)), '08:00:00', '17:00:00');
    $assign($invalidShift, $dayAfter);
    $invalidCheckin = $dayAfter . ' 00:08:30';
    $invalidInsert = $pdo->prepare('INSERT INTO ChamCong (MaNV, GioVao, GioRa, MaTB, MaCa, AnhVao) VALUES (?, ?, NULL, ?, ?, ?)');
    $invalidInsert->execute([$employeeId, $invalidCheckin, $deviceId, $invalidShift, $syntheticEvidence]);
    $invalidCheckout = $serviceAt(new DateTimeImmutable($dayAfter . ' 00:18:40', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_OUT');
    $invalidRead = $pdo->prepare('SELECT GioRa FROM ChamCong WHERE MaNV=? AND MaCa=? AND DATE(GioVao)=? ORDER BY MaCC DESC LIMIT 1');
    $invalidRead->execute([$employeeId, $invalidShift, $dayAfter]);
    $invalidCheckoutRow = $invalidRead->fetch(PDO::FETCH_ASSOC);
    $assert(($invalidCheckout['status'] ?? '') === 'error' && is_array($invalidCheckoutRow) && $invalidCheckoutRow['GioRa'] === null, 'an invalid 00:08 legacy check-in is not auto-converted into checkout');

    $nightShift = $makeShift('Rollback overnight shift ' . bin2hex(random_bytes(4)), '22:00:00', '06:00:00');
    $assign($nightShift, $yesterday);
    $overnightIn = $yesterday . ' 22:00:00';
    $overnightInsert = $pdo->prepare('INSERT INTO ChamCong (MaNV, GioVao, GioRa, MaTB, MaCa, AnhVao) VALUES (?, ?, NULL, ?, ?, ?)');
    $overnightInsert->execute([$employeeId, $overnightIn, $deviceId, $nightShift, $syntheticEvidence]);
    $overnight = $serviceAt(new DateTimeImmutable($today . ' 00:08:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_OUT');
    $overnightRead = $pdo->prepare('SELECT GioVao, GioRa, MaCa FROM ChamCong WHERE MaNV=? AND MaCa=? AND GioRa IS NOT NULL ORDER BY MaCC DESC LIMIT 1');
    $overnightRead->execute([$employeeId, $nightShift]);
    $overnightRow = $overnightRead->fetch(PDO::FETCH_ASSOC);
    $assert(($overnight['action'] ?? '') === 'checkout' && is_array($overnightRow) && str_contains((string)$overnightRow['GioRa'], '00:08:00'), '00:08 checkout completes yesterday 22:00-06:00 shift');

    $lateNightDate = $now->modify('+3 days')->format('Y-m-d');
    $lateNightNextDay = (new DateTimeImmutable($lateNightDate, $timezone))->modify('+1 day')->format('Y-m-d');
    $lateNightShift = $makeShift('Rollback overnight after-midnight ' . bin2hex(random_bytes(4)), '22:00:00', '06:00:00');
    $assign($lateNightShift, $lateNightDate);
    $lateNightCheckin = $serviceAt(new DateTimeImmutable($lateNightNextDay . ' 00:08:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_IN');
    $nightRead = $pdo->prepare('SELECT MaCC, GioVao, GioRa FROM ChamCong WHERE MaNV=? AND MaCa=? ORDER BY MaCC DESC LIMIT 1');
    $nightRead->execute([$employeeId, $lateNightShift]);
    $nightRow = $nightRead->fetch(PDO::FETCH_ASSOC);
    $assert(($lateNightCheckin['action'] ?? '') === 'checkin' && is_array($nightRow) && str_contains((string)$nightRow['GioVao'], '00:08:00'), 'first check-in after midnight uses previous day overnight assignment');
    $rapidNightScan = $serviceAt(new DateTimeImmutable($lateNightNextDay . ' 00:08:10', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_IN');
    $nightRead->execute([$employeeId, $lateNightShift]);
    $nightRow = $nightRead->fetch(PDO::FETCH_ASSOC);
    $assert(($rapidNightScan['action'] ?? '') === 'active' && is_array($nightRow) && $nightRow['GioRa'] === null, 'repeated overnight recognition cannot auto-checkout a new session');
    $nightCheckout = $serviceAt(new DateTimeImmutable($lateNightNextDay . ' 05:00:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_OUT');
    $nightRead->execute([$employeeId, $lateNightShift]);
    $nightRow = $nightRead->fetch(PDO::FETCH_ASSOC);
    $assert(($nightCheckout['status'] ?? '') === 'error' && is_array($nightRow) && $nightRow['GioRa'] === null, 'Overnight shift also disallows exit before the end');
    $nightCheckout = $serviceAt(new DateTimeImmutable($lateNightNextDay . ' 06:00:00', $timezone))->process($employeeId, $deviceId, $syntheticEvidence, 'CHECK_OUT');
    $assert(($nightCheckout['action'] ?? '') === 'checkout', 'Overnight checkout succeeds at the scheduled end');
} catch (Throwable $exception) {
    $failed++;
    fwrite(STDERR, 'FAIL - integration fixture error: ' . $exception->getMessage() . "\n");
} finally {
    if ($pdo->inTransaction()) $pdo->rollBack();
}

$assert(!$pdo->inTransaction(), 'all fixture changes were rolled back');
echo $failed === 0 ? "Rollback integration passed; no persistent rows or employee data changed.\n" : "Rollback integration had {$failed} failure(s); transaction rolled back.\n";
exit($failed === 0 ? 0 : 1);
