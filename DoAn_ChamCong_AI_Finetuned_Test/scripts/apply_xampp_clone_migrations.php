<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/Environment.php';
ProjectEnvironment::loadFile(__DIR__ . '/../.env');
require_once __DIR__ . '/../Model/Database.php';

$pdo = Database::getConnection();
$database = (string)$pdo->query('SELECT DATABASE()')->fetchColumn();
if ($database !== 'doan_chamcong_ai_finetuned_test') {
    throw new RuntimeException('Refusing clone migration outside doan_chamcong_ai_finetuned_test.');
}

$column = $pdo->prepare("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'NhanVien' AND COLUMN_NAME = 'DaXoa'");
$column->execute();
if ((int)$column->fetchColumn() === 0) {
    $pdo->exec('ALTER TABLE NhanVien ADD COLUMN DaXoa TINYINT(1) NOT NULL DEFAULT 0');
}

// Fine-tuned gallery is installed by the 20-table schema and must not be initialized from baseline embeddings.
$pdo->query('SELECT MaEmbedding FROM FaceEmbedding_Finetuned LIMIT 0');
$foreignKey = $pdo->prepare("SELECT COUNT(*) FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'FaceEmbedding_Finetuned' AND CONSTRAINT_NAME = 'FK_FaceEmbedding_Finetuned_NhanVien'");
$foreignKey->execute();
if ((int)$foreignKey->fetchColumn() === 0) {
    $pdo->exec('ALTER TABLE FaceEmbedding_Finetuned ADD CONSTRAINT FK_FaceEmbedding_Finetuned_NhanVien FOREIGN KEY (MaNV) REFERENCES NhanVien(MaNV)');
}

$rows = (int)$pdo->query('SELECT COUNT(*) FROM FaceEmbedding_Finetuned')->fetchColumn();
$employees = (int)$pdo->query('SELECT COUNT(*) FROM NhanVien')->fetchColumn();
echo "CLONE_SCHEMA_OK database={$database} employees={$employees} finetuned_gallery_rows={$rows}\\n";