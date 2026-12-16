<?php
declare(strict_types=1);

$dbName = $argv[1] ?? '';
if (PHP_SAPI !== 'cli' || $dbName !== 'pbl4_scan_qa_1216') {
    fwrite(STDERR, "Use only the disposable pbl4_scan_qa_1216 schema. Import the schema-only SQL first.\n");
    exit(2);
}
ob_start();
require_once __DIR__ . '/../Model/Database/Database.php';
require_once __DIR__ . '/../Service/ScanHistoryService.php';
require_once __DIR__ . '/../Controller/AttendanceController.php';
require_once __DIR__ . '/../Model/BO/ScanHistoryBO.php';

// Integration test: use an empty scan history and roll back every test row.
function checkScanHistory(bool $condition, string $message): void
{
    if (!$condition) {
        throw new RuntimeException($message);
    }
}

set_error_handler(static function (int $severity, string $message, string $file, int $line): bool {
    throw new ErrorException($message, 0, $severity, $file, $line);
});

$db = new PDO('mysql:host=127.0.0.1;port=3306;dbname=' . $dbName . ';charset=utf8mb4', 'root', '',
    [PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION, PDO::ATTR_DEFAULT_FETCH_MODE=>PDO::FETCH_ASSOC, PDO::ATTR_EMULATE_PREPARES=>false]);
checkScanHistory($db->query('SELECT DATABASE()')->fetchColumn() === $dbName, 'Disposable DB guard.');
checkScanHistory((int)$db->query('SELECT COUNT(*) FROM NhanVien')->fetchColumn() === 0, 'Fresh schema required.');
$db->exec("SET time_zone='+07:00'");
$db->exec("INSERT INTO VaiTro (MaVaiTro,TenVaiTro) VALUES (1,'Quản trị viên'), (2,'Nhân viên')");
$db->exec("INSERT INTO NhanVien (MaNV,HoTen,MaVaiTro) VALUES (1,'Admin QA',1)");
$db->prepare('INSERT INTO TaiKhoan (MaNV,TenDangNhap,MatKhau) VALUES (1,?,?)')->execute(['scan.qa.admin',password_hash('scan-fixture-only',PASSWORD_DEFAULT)]);
$db->exec("INSERT INTO CaLamViec (TenCa,GioBatDau,GioKetThuc) VALUES ('Ca QA','08:00','17:00')");
$db->exec("INSERT INTO LoaiLyDoQuet (MaCode,TenLyDo) VALUES
    ('KHONG_NHAN_DIEN','Không nhận diện được'),
    ('NHIEU_KHUON_MAT','Có nhiều khuôn mặt'),
    ('KHONG_CO_PHAN_CA','Không có phân ca'),
    ('CA_DA_KET_THUC','Ca đã kết thúc'),
    ('DA_HOAN_THANH','Đã hoàn thành chấm công')");
(new ReflectionProperty(Database::class,'connection'))->setValue(null,$db);
$model = new ScanHistoryBO($db);
$service = new ScanHistoryService($model);
$catalog = $db->query('SELECT MaLyDo, MaCode, TenLyDo FROM LoaiLyDoQuet ORDER BY MaLyDo')->fetchAll();
checkScanHistory(count($catalog) === 5, 'Expected five catalog entries.');
$roleId = (int)$db->query("SELECT MaVaiTro FROM VaiTro WHERE TenVaiTro = 'Nhân viên' ORDER BY MaVaiTro LIMIT 1")->fetchColumn();
$shiftId = (int)$db->query('SELECT MIN(MaCa) FROM CaLamViec')->fetchColumn();
checkScanHistory($roleId > 0 && $shiftId > 0, 'Clone fixture prerequisites are missing.');
$jpeg = base64_decode('/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAUDBAQEAwUEBAQFBQUGBwwIBwcHBw8LCwkMEQ8SEhEPERETFhwXExQaFRERGCEYGh0dHx8fExciJCIeJBweHx7/2wBDAQUFBQcGBw4ICA4eFBEUHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh4eHh7/wAARCAACAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD6QooorrOU/9k=', true);
checkScanHistory(is_string($jpeg) && getimagesizefromstring($jpeg) !== false, 'Synthetic non-face JPEG fixture is invalid.');
$ids = [];
$db->beginTransaction();

try {
    $fixtureEmployeeName = 'PBL4 Scan Fixture ' . bin2hex(random_bytes(4));
    $fixtureDeviceName = 'PBL4_SCAN_FIXTURE_' . bin2hex(random_bytes(4));
    $fixtureNullableDeviceName = 'PBL4_SCAN_NULL_FIXTURE_' . bin2hex(random_bytes(4));
    $employeeInsert = $db->prepare('INSERT INTO NhanVien (HoTen, MaVaiTro) VALUES (:name, :role_id)');
    $employeeInsert->execute(['name' => $fixtureEmployeeName, 'role_id' => $roleId]);
    $employeeId = (int)$db->lastInsertId();
    $deviceInsert = $db->prepare('INSERT INTO ThietBi (LoaiTB, TrangThai) VALUES (:name, 1)');
    $deviceInsert->execute(['name' => $fixtureDeviceName]);
    $deviceId = (int)$db->lastInsertId();
    $deviceInsert->execute(['name' => $fixtureNullableDeviceName]);
    $nullableDeviceId = (int)$db->lastInsertId();
    foreach ($catalog as $entry) {
        $code = (string)$entry['MaCode'];
        $knownEmployee = !in_array($code, ['KHONG_NHAN_DIEN', 'NHIEU_KHUON_MAT'], true);
        $employee = $knownEmployee ? $employeeId : null;
        $faceCount = $code === 'NHIEU_KHUON_MAT' ? 2 : 1;
        $id = $service->recordFailedScan($employee, $deviceId, $shiftId, $code, $jpeg, $faceCount, null, 'scan catalog integration test');
        checkScanHistory(is_int($id), 'Service did not insert ' . $code);
        $ids[$code] = $id;
        $row = $model->findPaginated(['reason' => $code, 'device_id' => $deviceId], 20, 0)[0] ?? [];
        checkScanHistory((int)($row['MaLanQuet'] ?? 0) === $id, 'Reason filter returned the wrong record.');
        checkScanHistory((int)$row['MaLyDo'] === (int)$entry['MaLyDo'], 'Reason ID did not match catalog lookup.');
        checkScanHistory($row['MaCode'] === $code && $row['TenLyDo'] === $entry['TenLyDo'], 'Joined catalog labels do not match.');
        checkScanHistory($model->findReasonIdByCode($code) === (int)$entry['MaLyDo'], 'Lookup returned the wrong ID.');
        checkScanHistory($model->countFiltered(['reason' => $code, 'device_id' => $deviceId]) === 1, 'Reason count filter failed.');
        checkScanHistory(hash_equals(hash('sha256', $jpeg), hash('sha256', $model->findImageById($id) ?? '')), 'JPEG bytes changed.');
        checkScanHistory($service->recordFailedScan($employee, $deviceId, $shiftId, $code, $jpeg, $faceCount) === null, 'Cooldown failed for ' . $code);
        echo 'REASON_PASS ' . $code . PHP_EOL;
    }

    $knownId = $ids['DA_HOAN_THANH'];
    $statement = $db->prepare('SELECT ThoiGianQuet FROM LichSuQuet WHERE MaLanQuet = :id');
    $statement->execute(['id' => $knownId]);
    $recordTime = new DateTimeImmutable((string)$statement->fetchColumn());
    checkScanHistory($model->existsRecentDuplicate($deviceId, $employeeId, 'DA_HOAN_THANH', $recordTime->modify('+29 seconds')->format('Y-m-d H:i:s')), '29-second cooldown failed.');
    checkScanHistory(!$model->existsRecentDuplicate($deviceId, $employeeId, 'DA_HOAN_THANH', $recordTime->modify('+30 seconds')->format('Y-m-d H:i:s')), '30-second boundary changed.');
    checkScanHistory(!$model->existsRecentDuplicate($deviceId, $employeeId, 'DA_HOAN_THANH', $recordTime->modify('+31 seconds')->format('Y-m-d H:i:s')), '31-second cooldown failed.');

    $age = $db->prepare('UPDATE LichSuQuet SET ThoiGianQuet = DATE_SUB(CURRENT_TIMESTAMP, INTERVAL 31 SECOND) WHERE MaLanQuet = :id');
    $age->execute(['id' => $ids['KHONG_NHAN_DIEN']]);
    checkScanHistory(is_int($service->recordFailedScan(null, $deviceId, $shiftId, 'KHONG_NHAN_DIEN', $jpeg)), 'Service did not allow a new scan after 30 seconds.');
    checkScanHistory(is_int($service->recordFailedScan(null, $nullableDeviceId, null, 'KHONG_NHAN_DIEN', $jpeg)), 'Nullable employee/shift tuple insert failed.');
    checkScanHistory($service->recordFailedScan(null, $nullableDeviceId, null, 'KHONG_NHAN_DIEN', $jpeg) === null, 'Nullable employee/shift tuple cooldown failed.');
    echo 'COOLDOWN_PASS before/at/after 30 seconds, NULL employee/device' . PHP_EOL;

    $invalidRejected = false;
    try {
        $service->recordFailedScan(null, null, null, 'INVALID_REASON', $jpeg);
    } catch (InvalidArgumentException) {
        $invalidRejected = true;
    }
    checkScanHistory($invalidRejected, 'Unknown code was accepted.');
    $fkRejected = false;
    try {
        $invalidId = (int)$db->query('SELECT MAX(MaLyDo) + 1000 FROM LoaiLyDoQuet')->fetchColumn();
        $statement = $db->prepare('INSERT INTO LichSuQuet (MaLyDo, AnhQuet) VALUES (:reason_id, :image)');
        $statement->bindValue(':reason_id', $invalidId, PDO::PARAM_INT);
        $statement->bindValue(':image', $jpeg, PDO::PARAM_LOB);
        $statement->execute();
    } catch (PDOException $exception) {
        $fkRejected = ($exception->errorInfo[1] ?? null) === 1452;
    }
    checkScanHistory($fkRejected, 'Invalid reason FK was accepted.');
    echo 'VALIDATION_AND_FK_PASS' . PHP_EOL;

    $scanDate = $recordTime->format('Y-m-d');
    $filters = ['date' => $scanDate, 'reason' => 'DA_HOAN_THANH', 'employee_id' => $employeeId, 'device_id' => $deviceId];
    checkScanHistory($model->countFiltered($filters) === 1, 'Combined filters failed.');
    $firstPage = array_column($model->findPaginated([], 2, 0), 'MaLanQuet');
    $secondPage = array_column($model->findPaginated([], 2, 2), 'MaLanQuet');
    checkScanHistory(count($firstPage) === 2 && count($secondPage) === 2 && array_intersect($firstPage, $secondPage) === [], 'Pagination failed.');
    echo 'FILTER_AND_PAGINATION_PASS' . PHP_EOL;

    $adminId = (int)$db->query("SELECT tk.MaTK FROM TaiKhoan tk JOIN NhanVien nv ON nv.MaNV=tk.MaNV JOIN VaiTro vt ON vt.MaVaiTro=nv.MaVaiTro WHERE vt.TenVaiTro='Quản trị viên' ORDER BY tk.MaTK LIMIT 1")->fetchColumn();
    checkScanHistory($adminId > 0, 'Clone Admin fixture prerequisite is missing.');
    $_SESSION = ['user_id' => $adminId, 'ma_vai_tro' => 1];
    $controller = new AttendanceController();
    $render = static function (array $filters = []) use ($controller): array {
        $_GET = $filters + ['action' => 'attendance', 'tab' => 'scan_history'];
        http_response_code(200);
        ob_start();
        try {
            $controller->index();
            return ['status' => http_response_code(), 'html' => ob_get_contents()];
        } finally {
            ob_end_clean();
        }
    };
    $response = $render();
    checkScanHistory($response['status'] === 200, 'Admin scan history controller failed.');
    $html = $response['html'];
    foreach ($catalog as $entry) {
        checkScanHistory(str_contains($html, '<td data-label="Lý do">' . htmlspecialchars($entry['TenLyDo'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') . '</td>'), 'UI did not render TenLyDo.');
    }
    checkScanHistory(str_contains($html, 'action=scan_history_image'), 'Protected image URL changed.');
    $response = $render(['reason' => 'DA_HOAN_THANH', 'employee_id' => $employeeId, 'device_id' => $deviceId]);
    checkScanHistory($response['status'] === 200 && str_contains($response['html'], '<td data-label="Lý do">Đã hoàn thành chấm công</td>'), 'Controller reason filter failed.');
    checkScanHistory(!str_contains($response['html'], '<td data-label="Lý do">Không nhận diện được</td>'), 'Controller reason filter leaked another reason.');
    checkScanHistory($render(['reason' => 'INVALID_REASON'])['status'] === 422, 'Invalid reason filter was not rejected.');
    echo 'CONTROLLER_VIEW_TENLYDO_AND_IMAGE_PASS' . PHP_EOL;
} finally {
    if ($db->inTransaction()) {
        $db->rollBack();
    }
}

foreach ([['NhanVien', 'MaNV', $employeeId ?? 0], ['ThietBi', 'MaTB', $deviceId ?? 0], ['ThietBi', 'MaTB', $nullableDeviceId ?? 0]] as [$table, $key, $id]) {
    if ($id > 0) {
        $statement = $db->prepare("SELECT COUNT(*) FROM {$table} WHERE {$key} = :id");
        $statement->execute(['id' => $id]);
        checkScanHistory((int)$statement->fetchColumn() === 0, 'Fixture row remained after transaction rollback.');
    }
}
if (isset($fixtureEmployeeName)) {
    $statement = $db->prepare('SELECT COUNT(*) FROM NhanVien WHERE HoTen = :name');
    $statement->execute(['name' => $fixtureEmployeeName]);
    checkScanHistory((int)$statement->fetchColumn() === 0, 'Synthetic employee fixture was not cleaned.');
}

echo 'CLEANUP_PASS rollback; AUTO_INCREMENT not reset' . PHP_EOL;
ob_end_flush();
