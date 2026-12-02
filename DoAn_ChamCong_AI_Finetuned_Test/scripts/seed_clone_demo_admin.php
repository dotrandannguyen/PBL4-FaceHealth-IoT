<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/Environment.php';
ProjectEnvironment::loadFile(__DIR__ . '/../.env');

$allowedDatabases = ['pbl4_arcface_finetuned_test', 'pbl4_buffalo_original_test'];
$database = (string)(getenv('MARIADB_DATABASE') ?: '');
$host = (string)(getenv('MARIADB_HOST') ?: '');
$port = (string)(getenv('MARIADB_PORT') ?: '');
$user = (string)(getenv('MARIADB_USER') ?: '');
$password = (string)(getenv('CLONE_DEMO_ADMIN_PASSWORD') ?: '');
if (!in_array($database, $allowedDatabases, true) || $host !== '127.0.0.1' || $port !== '3311' || $user !== 'pbl4_clone_app') {
    throw new RuntimeException('Refusing to seed outside the clone-local database allowlist.');
}
if (strlen($password) < 20) {
    throw new RuntimeException('CLONE_DEMO_ADMIN_PASSWORD must contain at least 20 characters.');
}
$pdo = new PDO(
    sprintf('mysql:host=%s;port=%s;dbname=%s;charset=utf8mb4', $host, $port, $database),
    $user,
    (string)(getenv('MARIADB_PASSWORD') ?: ''),
    [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION, PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC]
);
$existing = $pdo->query("SELECT TenDangNhap, MatKhau FROM TaiKhoan WHERE LoaiTaiKhoan = 'ADMIN' AND MaNV IS NULL")->fetchAll();
if ($existing !== []) {
    if (count($existing) === 1 && $existing[0]['TenDangNhap'] === 'pbl4-demo-admin' && password_verify($password, (string)$existing[0]['MatKhau'])) {
        fwrite(STDOUT, "DEMO_ADMIN_ALREADY_PRESENT {$database}\n");
        exit(0);
    }
    throw new RuntimeException('A different standalone Admin already exists; refusing to overwrite it.');
}
$statement = $pdo->prepare("INSERT INTO TaiKhoan (MaNV, LoaiTaiKhoan, TenDangNhap, MatKhau) VALUES (NULL, 'ADMIN', :username, :password)");
$statement->execute(['username' => 'pbl4-demo-admin', 'password' => password_hash($password, PASSWORD_DEFAULT)]);
fwrite(STDOUT, "DEMO_ADMIN_CREATED {$database}\n");