<?php
declare(strict_types=1);

// Retired mutating demo seeder. This compatibility entrypoint is intentionally read-only.
require_once __DIR__ . '/../Service/Environment.php';
ProjectEnvironment::loadFile(__DIR__ . '/../.env');
require_once __DIR__ . '/../Model/Database/Database.php';
Database::assertFineTunedCloneConnection();
$pdo = Database::getConnection();
$summary = [
    'database' => (string)$pdo->query('SELECT DATABASE()')->fetchColumn(),
    'employee_role_count' => (int)$pdo->query("SELECT COUNT(*) FROM VaiTro WHERE TenVaiTro = 'Nhân viên'")->fetchColumn(),
    'device_count' => (int)$pdo->query('SELECT COUNT(*) FROM ThietBi')->fetchColumn(),
];
echo json_encode(['mode' => 'READ_ONLY', 'summary' => $summary], JSON_UNESCAPED_UNICODE | JSON_PRETTY_PRINT) . PHP_EOL;
