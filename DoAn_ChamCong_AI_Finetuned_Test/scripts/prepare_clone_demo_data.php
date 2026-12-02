<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/Environment.php';
ProjectEnvironment::loadFile(__DIR__ . '/../.env');

$allowedDatabases = ['pbl4_arcface_finetuned_test', 'pbl4_buffalo_original_test'];
$host = (string)(getenv('MARIADB_HOST') ?: '');
$port = (string)(getenv('MARIADB_PORT') ?: '');
$database = (string)(getenv('MARIADB_DATABASE') ?: '');
$user = (string)(getenv('MARIADB_USER') ?: '');
$password = (string)(getenv('MARIADB_PASSWORD') ?: '');

if (getenv('CLONE_TEST_DB_WRITES_ENABLED') !== '1') {
    throw new RuntimeException('Test database writes are disabled; launch the clone with -EnableTestDbWrites first.');
}
if (getenv('KIOSK_ATTENDANCE_WRITES_ENABLED') !== '0') {
    throw new RuntimeException('Refusing setup unless kiosk attendance writes remain disabled.');
}
if ($host !== '127.0.0.1' || $port !== '3311'
    || !in_array($database, $allowedDatabases, true)
    || $user !== 'pbl4_clone_app' || $password === '') {
    throw new RuntimeException('Refusing database settings outside the clone-local allowlist.');
}
if ($database !== 'pbl4_arcface_finetuned_test') {
    throw new RuntimeException('Demo preparation is limited to the Fine-tuned clone schema.');
}

$pdo = new PDO(
    sprintf('mysql:host=%s;port=%s;dbname=%s;charset=utf8mb4', $host, $port, $database),
    $user,
    $password,
    [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION, PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC]
);

$pdo->beginTransaction();
try {
    $roleQuery = $pdo->prepare('SELECT MaVaiTro FROM VaiTro WHERE TenVaiTro = :role ORDER BY MaVaiTro');
    $roleQuery->execute(['role' => 'Nhân viên']);
    $roleIds = array_map('intval', $roleQuery->fetchAll(PDO::FETCH_COLUMN));
    if (count($roleIds) > 1) {
        throw new RuntimeException('Multiple Nhân viên roles exist; refusing ambiguous setup.');
    }
    if ($roleIds === []) {
        $roleInsert = $pdo->prepare('INSERT INTO VaiTro (TenVaiTro) VALUES (:role)');
        $roleInsert->execute(['role' => 'Nhân viên']);
        $roleIds = [(int)$pdo->lastInsertId()];
        $roleSeeded = true;
    } else {
        $roleSeeded = false;
    }

    $deviceRows = $pdo->query('SELECT MaTB, LoaiTB, TrangThai FROM ThietBi ORDER BY MaTB')->fetchAll();
    if (count($deviceRows) > 1) {
        throw new RuntimeException('Multiple devices exist; refusing to guess which device is the clone webcam.');
    }
    if ($deviceRows === []) {
        $deviceInsert = $pdo->prepare('INSERT INTO ThietBi (LoaiTB, TrangThai) VALUES (:type, :status)');
        $deviceInsert->execute([
            'type' => 'Clone webcam test (chưa kiểm chứng)',
            'status' => 'OFFLINE',
        ]);
        $deviceId = (int)$pdo->lastInsertId();
        $deviceSeeded = true;
    } else {
        $deviceId = (int)$deviceRows[0]['MaTB'];
        $deviceSeeded = false;
    }

    $pdo->commit();
    fwrite(STDOUT, 'EMPLOYEE_ROLE_ID=' . $roleIds[0] . PHP_EOL);
    fwrite(STDOUT, 'EMPLOYEE_ROLE_CREATED=' . ($roleSeeded ? 'yes' : 'no') . PHP_EOL);
    fwrite(STDOUT, 'CLONE_CAMERA_DEVICE_ID=' . $deviceId . PHP_EOL);
    fwrite(STDOUT, 'CLONE_CAMERA_DEVICE_CREATED=' . ($deviceSeeded ? 'yes' : 'no') . PHP_EOL);
    fwrite(STDOUT, 'CLONE_CAMERA_DEVICE_STATUS=OFFLINE' . PHP_EOL);
    fwrite(STDOUT, 'CAMERA_ACTIVATED=no' . PHP_EOL);
} catch (Throwable $exception) {
    if ($pdo->inTransaction()) {
        $pdo->rollBack();
    }
    throw $exception;
}