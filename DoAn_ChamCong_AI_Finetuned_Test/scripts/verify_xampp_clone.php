<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/Environment.php';
ProjectEnvironment::loadFile(__DIR__ . '/../.env');
require_once __DIR__ . '/../Model/Database.php';

$pdo = Database::getConnection();
Database::assertFineTunedCloneConnection();
$gallery = Database::faceEmbeddingTable();

$schema = file_get_contents(__DIR__ . '/../database/pbl4_finetuned_schema.sql');
if ($schema === false) {
    throw new RuntimeException('Cannot read the application schema.');
}
preg_match_all('/^CREATE TABLE\s+(?:IF NOT EXISTS\s+)?`?([a-z0-9_]+)`?/mi', $schema, $matches);
$required = array_unique(array_map('strtolower', $matches[1]));
if (count($required) !== 19) {
    throw new RuntimeException('Expected a 19-table installation schema.');
}

$actual = $pdo->query(
    "SELECT LOWER(TABLE_NAME) FROM information_schema.TABLES
     WHERE TABLE_SCHEMA = DATABASE() AND TABLE_TYPE = 'BASE TABLE'"
)->fetchAll(PDO::FETCH_COLUMN);
$missing = array_values(array_diff($required, $actual));
if ($missing !== []) {
    throw new RuntimeException('Missing application tables: ' . implode(', ', $missing));
}

$pdo->query("SELECT MaEmbedding, MaNV, VectorData, AnhKhuonMat FROM `{$gallery}` LIMIT 0");
echo json_encode([
    'status' => 'PASS',
    'required_tables' => count($required),
    'legacy_tables_retained' => array_values(array_diff($actual, $required)),
    'face_gallery' => $gallery,
], JSON_THROW_ON_ERROR | JSON_PRETTY_PRINT), PHP_EOL;
