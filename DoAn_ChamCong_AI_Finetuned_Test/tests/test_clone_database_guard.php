<?php
declare(strict_types=1);
require_once __DIR__ . '/../Model/Database.php';

if (!in_array('mysql', PDO::getAvailableDrivers(), true)) {
    fwrite(STDOUT, "SKIP: PDO MySQL driver unavailable.\n");
    exit(2);
}

$keys = ['MARIADB_HOST', 'MARIADB_PORT', 'MARIADB_DATABASE', 'MARIADB_USER', 'MARIADB_PASSWORD'];
$previous = [];
foreach ($keys as $key) {
    $previous[$key] = getenv($key);
}
$base = [
    'MARIADB_HOST' => '127.0.0.1',
    'MARIADB_PORT' => '3311',
    'MARIADB_DATABASE' => 'pbl4_arcface_finetuned_test',
    'MARIADB_USER' => 'pbl4_clone_app',
    'MARIADB_PASSWORD' => 'test-only',
];
$cases = [
    ['MARIADB_DATABASE' => 'DoAn_ChamCong_AI_MariaDB'],
    ['MARIADB_DATABASE' => 'DoAn_ChamCong_AI'],
    ['MARIADB_HOST' => 'localhost'],
    ['MARIADB_PORT' => '3306'],
    ['MARIADB_USER' => 'root'],
    ['MARIADB_PASSWORD' => ''],
];
try {
    foreach ($cases as $overrides) {
        foreach ($base as $key => $value) {
            putenv($key . '=' . $value);
        }
        foreach ($overrides as $key => $value) {
            putenv($key . '=' . $value);
        }

        try {
            Database::getConnection();
        } catch (RuntimeException $exception) {
            if (str_contains($exception->getMessage(), 'Refusing database settings')) {
                continue;
            }
            throw $exception;
        }
        throw new RuntimeException('Unsafe DB configuration was accepted.');
    }
    fwrite(STDOUT, "Clone database guard PASS\n");
} finally {
    foreach ($previous as $key => $value) {
        if ($value === false) {
            putenv($key);
        } else {
            putenv($key . '=' . $value);
        }
    }
}
