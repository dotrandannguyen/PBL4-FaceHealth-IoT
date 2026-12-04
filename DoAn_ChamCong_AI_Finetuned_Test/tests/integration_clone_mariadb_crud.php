<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/Environment.php';
ProjectEnvironment::loadFile(__DIR__ . '/../.env');
putenv('FACE_EMBEDDING_NAMESPACE=finetuned');
require_once __DIR__ . '/../Model/Database.php';
require_once __DIR__ . '/../Model/BO/EmployeeBO.php';
require_once __DIR__ . '/../Model/BO/ShiftBO.php';

// This integration test uses MySQL TEMPORARY TABLEs on the clone connection.
// All fixtures vanish when this CLI process exits; persistent tables are read-only.
$pdo = Database::getConnection();
$database = (string)$pdo->query('SELECT DATABASE()')->fetchColumn();
$port = (int)$pdo->query('SELECT @@port')->fetchColumn();
if ($database !== 'doan_chamcong_ai_finetuned_test' || $port !== 3306) {
    throw new RuntimeException('Refusing integration test outside XAMPP clone database on port 3306.');
}
try {
    $pdo->exec(<<<'SQL'
        CREATE TEMPORARY TABLE VaiTro (MaVaiTro INT PRIMARY KEY, TenVaiTro VARCHAR(80));
        CREATE TEMPORARY TABLE NhanVien (MaNV INT PRIMARY KEY AUTO_INCREMENT, HoTen VARCHAR(100), MaVaiTro INT, DaXoa TINYINT NOT NULL DEFAULT 0) AUTO_INCREMENT=9000000;
        CREATE TEMPORARY TABLE FaceEmbedding (MaEmbedding INT PRIMARY KEY AUTO_INCREMENT, MaNV INT, VectorData BLOB);
        CREATE TEMPORARY TABLE FaceEmbedding_Finetuned (MaEmbedding INT PRIMARY KEY AUTO_INCREMENT, MaNV INT, VectorData BLOB);
        CREATE TEMPORARY TABLE TaiKhoan (MaTK INT PRIMARY KEY AUTO_INCREMENT, MaNV INT, TenDangNhap VARCHAR(100));
        CREATE TEMPORARY TABLE CaLamViec (
            MaCa INT PRIMARY KEY AUTO_INCREMENT,
            TenCa VARCHAR(80),
            GioBatDau TIME,
            GioKetThuc TIME,
            TrangThai TINYINT
        ) AUTO_INCREMENT=3;
        CREATE TEMPORARY TABLE PhanCaNhanVien (MaPhanCa INT PRIMARY KEY AUTO_INCREMENT, MaNV INT, MaCa INT, NgayLamViec DATE, UNIQUE KEY uniq_employee_day (MaNV, NgayLamViec));
        CREATE TEMPORARY TABLE ChamCong (MaCC INT PRIMARY KEY AUTO_INCREMENT, MaNV INT, MaCa INT, GioVao DATETIME);
        SQL);
} catch (PDOException $exception) {
    if (in_array((string)$exception->getCode(), ['1044', '42000'], true)) {
        fwrite(STDOUT, "SKIP: app account intentionally lacks CREATE TEMPORARY TABLES; persistent table fixtures were not attempted.\n");
        exit(0);
    }
    throw $exception;
}
$pdo->exec("INSERT INTO VaiTro VALUES (2, 'Nhân viên'); INSERT INTO CaLamViec (MaCa, TrangThai) VALUES (1,1),(2,1)");

$checks = 0;
$assert = static function (bool $condition, string $message) use (&$checks): void {
    $checks++;
    if (!$condition) {
        throw new RuntimeException($message);
    }
};
$employees = new EmployeeBO($pdo);
$shifts = new ShiftBO($pdo);

$assert($shifts->createShift('Fixture ca mới', '09:00', '18:00') === true, 'create shift through BO');
$newShiftId = (int)$pdo->query("SELECT MaCa FROM CaLamViec WHERE TenCa = 'Fixture ca mới'")->fetchColumn();
$assert($newShiftId >= 3, 'read newly created shift');
$assert($shifts->createShift('Fixture ca mới', '09:00', '18:00') === false, 'duplicate shift is rejected');
$assert($shifts->updateShift($newShiftId, 'Fixture ca cập nhật', '10:00', '19:00') === 'updated', 'update shift through BO');
$assert($shifts->disableShift($newShiftId), 'disable shift through BO');
$assert($shifts->enableShift($newShiftId), 'restore shift through BO');
$assert($shifts->deleteShift($newShiftId) === 'deleted', 'delete unused fixture shift through BO');
$assert($shifts->deleteShift(9999999) === 'not_found', 'missing shift is reported without side effects');

$id = $employees->createEmployee('Fixture Clone');
$assert($id >= 9000000, 'created fixture in temporary employee table');
$assert((string)$employees->findById($id)['HoTen'] === 'Fixture Clone', 'read newly created employee');
$employees->updateEmployee($id, 'Fixture Updated');
$assert((string)$employees->findById($id)['HoTen'] === 'Fixture Updated', 'read updated employee');
$assert($employees->softDelete($id) === true && $employees->findById($id) === null, 'soft-delete employee');
$assert(count($employees->findInactive()) === 1, 'read departed employee');
$assert($employees->restore($id) === true && $employees->findById($id) !== null, 'restore employee');
$shifts->saveAssignment($id, 1, '2030-05-06');
$pdo->prepare('INSERT INTO ChamCong (MaNV,GioVao) VALUES (?,?)')->execute([$id, '2030-05-06 08:00:00']);
try {
    $shifts->saveAssignment($id, 2, '2030-05-06');
    throw new RuntimeException('Attended shift was changed');
} catch (InvalidArgumentException $exception) {
    $assert(str_contains($exception->getMessage(), 'chấm công'), 'MariaDB attended shift guard');
}
$assert((int)$pdo->query('SELECT MaCa FROM PhanCaNhanVien')->fetchColumn() === 1, 'MariaDB shift unchanged');
$assert($employees->deleteIfUnreferenced($id) === EmployeeBO::DELETE_HAS_RELATED_DATA, 'hard delete blocked by history');

// Verify transaction rollback: Monday would insert, Tuesday has attendance and must abort the batch.
$pdo->prepare('INSERT INTO ChamCong (MaNV,GioVao) VALUES (?,?)')->execute([$id, '2030-05-14 08:00:00']);
try {
    $shifts->bulkAssign([$id], 1, '2030-05-13', '2030-05-14', [1, 2]);
    throw new RuntimeException('Bulk schedule should have rolled back on attended day.');
} catch (InvalidArgumentException $exception) {
    $assert(str_contains($exception->getMessage(), 'chấm công'), 'bulk assignment rejects attended day');
}
$rollbackCount = (int)$pdo->query("SELECT COUNT(*) FROM PhanCaNhanVien WHERE NgayLamViec BETWEEN '2030-05-13' AND '2030-05-14'")->fetchColumn();
$assert($rollbackCount === 0, 'bulk assignment rolls back earlier inserts');

// Verify copy-week rollback after a prior target-day insert is staged.
$pdo->exec("INSERT INTO PhanCaNhanVien (MaNV,MaCa,NgayLamViec) VALUES ({$id},1,'2030-06-03'),({$id},1,'2030-06-04')");
$pdo->prepare('INSERT INTO ChamCong (MaNV,GioVao) VALUES (?,?)')->execute([$id, '2030-06-11 08:00:00']);
try {
    $shifts->copyWeek('2030-06-03', '2030-06-10');
    throw new RuntimeException('Copy-week should have rolled back on attended target day.');
} catch (InvalidArgumentException $exception) {
    $assert(str_contains($exception->getMessage(), 'chấm công'), 'copy week rejects attended target day');
}
$copyRollback = (int)$pdo->query("SELECT COUNT(*) FROM PhanCaNhanVien WHERE NgayLamViec BETWEEN '2030-06-10' AND '2030-06-16'")->fetchColumn();
$assert($copyRollback === 0, 'copy-week rolls back earlier inserts');

echo "PASS: {$checks} XAMPP temporary-table CRUD/shift assertions; persistent tables untouched.\n";
