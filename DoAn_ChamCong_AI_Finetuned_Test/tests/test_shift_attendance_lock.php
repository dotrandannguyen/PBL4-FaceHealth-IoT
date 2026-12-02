<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/ShiftModel.php';

if (!in_array('sqlite', PDO::getAvailableDrivers(), true)) {
    fwrite(STDERR, "SKIP: PDO SQLite driver is unavailable.\n");
    exit(2);
}

$pdo = new PDO('sqlite::memory:', null, null, [
    PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
    PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
]);
$pdo->exec(<<<'SQL'
    CREATE TABLE VaiTro (MaVaiTro INTEGER PRIMARY KEY, TenVaiTro TEXT);
    CREATE TABLE NhanVien (MaNV INTEGER PRIMARY KEY, HoTen TEXT, MaVaiTro INTEGER, DaXoa INTEGER DEFAULT 0);
    CREATE TABLE CaLamViec (MaCa INTEGER PRIMARY KEY, TrangThai INTEGER);
    CREATE TABLE PhanCaNhanVien (MaPhanCa INTEGER PRIMARY KEY, MaNV INTEGER, MaCa INTEGER, NgayLamViec TEXT, UNIQUE(MaNV, NgayLamViec));
    CREATE TABLE ChamCong (MaCC INTEGER PRIMARY KEY, MaNV INTEGER, GioVao TEXT);
    INSERT INTO VaiTro VALUES (1, 'Quản trị viên'), (2, 'Nhân viên');
    INSERT INTO NhanVien VALUES (2, 'A', 2, 0), (3, 'B', 2, 0);
    INSERT INTO CaLamViec VALUES (1, 1), (2, 1);
    INSERT INTO PhanCaNhanVien VALUES
        (10, 3, 1, '2026-11-10'),
        (11, 2, 1, '2026-11-02'),
        (12, 3, 2, '2026-11-03');
    INSERT INTO ChamCong VALUES
        (20, 3, '2026-11-10 08:01:00'),
        (21, 3, '2026-11-11 08:00:00');
    SQL);

$model = new ShiftModel($pdo);
$checks = 0;
$assert = static function (bool $condition, string $message) use (&$checks): void {
    $checks++;
    if (!$condition) {
        throw new RuntimeException('FAIL: ' . $message);
    }
};
$expectBlocked = static function (callable $action, string $message) use ($assert): void {
    try {
        $action();
    } catch (InvalidArgumentException $exception) {
        $assert(str_contains($exception->getMessage(), 'chấm công'), $message);
        return;
    }
    throw new RuntimeException('FAIL: ' . $message);
};
$shiftOn = static function (int $employeeId, string $day) use ($pdo): ?int {
    $statement = $pdo->prepare('SELECT MaCa FROM PhanCaNhanVien WHERE MaNV = ? AND NgayLamViec = ?');
    $statement->execute([$employeeId, $day]);
    $value = $statement->fetchColumn();
    return $value === false ? null : (int)$value;
};

$expectBlocked(fn() => $model->saveAssignment(3, 2, '2026-11-10'), 'single upsert cannot change attended shift');
$assert($shiftOn(3, '2026-11-10') === 1, 'attended shift remains unchanged');
$model->saveAssignment(3, 1, '2026-11-10');
$assert($shiftOn(3, '2026-11-10') === 1, 'same shift is a no-op');
$expectBlocked(fn() => $model->saveAssignment(3, 1, '2026-11-11'), 'single insert cannot backfill attended day');
$assert($shiftOn(3, '2026-11-11') === null, 'attended day has no new assignment');
$expectBlocked(fn() => $model->updateAssignmentShift(10, 2), 'editing assignment cannot change attended shift');
$assert($shiftOn(3, '2026-11-10') === 1, 'edit rollback preserves old shift');

$expectBlocked(
    fn() => $model->bulkAssign([2, 3], 2, '2026-11-10', '2026-11-10', [2]),
    'bulk assignment rejects attended employee'
);
$assert($shiftOn(2, '2026-11-10') === null, 'bulk rollback removes earlier valid insert');
$assert($shiftOn(3, '2026-11-10') === 1, 'bulk rollback preserves attended shift');

$expectBlocked(fn() => $model->copyWeek('2026-11-02', '2026-11-09'), 'week copy rejects attended target');
$assert($shiftOn(2, '2026-11-09') === null, 'week copy rolls back earlier target insert');
$assert($shiftOn(3, '2026-11-10') === 1, 'week copy preserves attended shift');

$model->saveAssignment(2, 1, '2026-11-12');
$assert($shiftOn(2, '2026-11-12') === 1, 'unattended assignment still works');
$result = $model->bulkAssign([2], 2, '2026-11-12', '2026-11-12', [4]);
$assert($result['updated'] === 1 && $shiftOn(2, '2026-11-12') === 2, 'unattended bulk update still works');

echo "PASS: {$checks} attended-shift and rollback assertions.\n";
