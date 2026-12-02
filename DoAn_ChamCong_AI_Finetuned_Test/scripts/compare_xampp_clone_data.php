<?php
declare(strict_types=1);

$host = getenv('MARIADB_HOST') ?: '127.0.0.1';
$port = getenv('MARIADB_PORT') ?: '3306';
$user = getenv('MARIADB_USER') ?: 'root';
$password = getenv('MARIADB_PASSWORD');
$clone = getenv('MARIADB_DATABASE') ?: '';
$source = 'doan_chamcong_ai_mariadb';
if ($host !== '127.0.0.1' || $port !== '3306' || $user !== 'root'
    || ($password !== false && $password !== '') || $clone !== 'doan_chamcong_ai_finetuned_test') {
    fwrite(STDERR, "Refusing comparison outside the local XAMPP clone allowlist.\n");
    exit(2);
}
$options = [
    PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION,
    PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_NUM,
    PDO::ATTR_EMULATE_PREPARES => false,
    PDO::MYSQL_ATTR_INIT_COMMAND => 'SET SESSION TRANSACTION READ ONLY',
];
$connect = static fn(string $database): PDO => new PDO(
    "mysql:host=127.0.0.1;port=3306;dbname={$database};charset=utf8mb4",
    'root',
    $password === false ? '' : $password,
    $options
);
$left = $connect($source);
$right = $connect($clone);
$tables = $left->query("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA = 'doan_chamcong_ai_mariadb' AND TABLE_TYPE = 'BASE TABLE' ORDER BY TABLE_NAME")->fetchAll(PDO::FETCH_COLUMN);
$results = [];
$allMatch = true;
foreach ($tables as $table) {
    $safeTable = str_replace('`', '``', (string)$table);
    $getColumns = static function(PDO $pdo, string $schema, string $table): array {
        $statement = $pdo->prepare('SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA = :schema AND TABLE_NAME = :table ORDER BY ORDINAL_POSITION');
        $statement->execute(['schema' => $schema, 'table' => $table]);
        return $statement->fetchAll(PDO::FETCH_COLUMN);
    };
    $sourceColumns = $getColumns($left, $source, (string)$table);
    $cloneColumns = $getColumns($right, $clone, (string)$table);
    $common = array_values(array_intersect($sourceColumns, $cloneColumns));
    if (!$common) {
        $results[$table] = ['status' => 'FAIL', 'reason' => 'No common columns'];
        $allMatch = false;
        continue;
    }
    $pkQuery = $left->prepare("SELECT COLUMN_NAME FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA = :schema AND TABLE_NAME = :table AND CONSTRAINT_NAME = 'PRIMARY' ORDER BY ORDINAL_POSITION");
    $pkQuery->execute(['schema' => $source, 'table' => $table]);
    $order = array_values(array_intersect($pkQuery->fetchAll(PDO::FETCH_COLUMN), $common));
    if (!$order) { $order = $common; }
    $quoted = implode(', ', array_map(static fn($name) => '`' . str_replace('`', '``', $name) . '`', $common));
    $orderSql = implode(', ', array_map(static fn($name) => '`' . str_replace('`', '``', $name) . '`', $order));
    $hashTable = static function(PDO $pdo, string $db, string $tableName, string $columns, string $orderSql): array {
        $dbq = str_replace('`', '``', $db);
        $tableq = str_replace('`', '``', $tableName);
        $statement = $pdo->query("SELECT {$columns} FROM `{$dbq}`.`{$tableq}` ORDER BY {$orderSql}");
        $hash = hash_init('sha256');
        $rows = 0;
        while ($row = $statement->fetch(PDO::FETCH_NUM)) {
            $rows++;
            foreach ($row as $value) {
                if ($value === null) { hash_update($hash, "\0"); continue; }
                $value = (string)$value;
                hash_update($hash, "\1" . pack('N', strlen($value)) . $value);
            }
            hash_update($hash, "\n");
        }
        return ['rows' => $rows, 'sha256' => hash_final($hash)];
    };
    $a = $hashTable($left, $source, (string)$table, $quoted, $orderSql);
    $b = $hashTable($right, $clone, (string)$table, $quoted, $orderSql);
    $match = $a === $b;
    $allMatch = $allMatch && $match;
    $results[$table] = ['status' => $match ? 'PASS' : 'FAIL', 'source_rows' => $a['rows'], 'clone_rows' => $b['rows'], 'common_columns' => count($common), 'source_sha256' => $a['sha256'], 'clone_sha256' => $b['sha256']];
}
echo json_encode(['status' => $allMatch ? 'PASS' : 'FAIL', 'source' => $source, 'clone' => $clone, 'tables_compared' => count($tables), 'comparison' => 'row content hashes on common source columns; clone-only DaXoa is intentionally excluded', 'tables' => $results], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES), PHP_EOL;
exit($allMatch ? 0 : 1);