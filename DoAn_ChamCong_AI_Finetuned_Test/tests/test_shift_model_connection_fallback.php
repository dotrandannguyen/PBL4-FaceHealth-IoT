<?php
declare(strict_types=1);

$source = file_get_contents(__DIR__ . '/../Model/DAO/ShiftDAO.php');
if (!is_string($source)) {
    fwrite(STDERR, "FAIL: cannot read ShiftModel.php\n");
    exit(1);
}
if (!preg_match('/private function connection\(\): PDO\s*\{([^}]*)\}/s', $source, $matches)) {
    fwrite(STDERR, "FAIL: ShiftModel connection accessor not found\n");
    exit(1);
}
$body = $matches[1];
if (!str_contains($body, 'Database::getConnection()')) {
    fwrite(STDERR, "FAIL: default connection must use Database::getConnection()\n");
    exit(1);
}
if (str_contains($body, '$this->connection()')) {
    fwrite(STDERR, "FAIL: recursive connection fallback detected\n");
    exit(1);
}
fwrite(STDOUT, "PASS: ShiftModel default connection falls back to shared Database connection without recursion\n");
