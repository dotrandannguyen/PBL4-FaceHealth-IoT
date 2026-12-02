<?php
declare(strict_types=1);

$root = dirname(__DIR__);
$required = [
    $root . '/Model/Database/Database.php',
    $root . '/Model/BO/EmployeeBO.php',
    $root . '/Model/BO/AccountBO.php',
    $root . '/Model/BO/ShiftBO.php',
];
foreach ($required as $file) {
    if (!is_file($file)) { fwrite(STDERR, "Missing MVC file: $file\n"); exit(1); }
}
require_once $root . '/Model/BO/EmployeeBO.php';
require_once $root . '/Model/BO/AccountBO.php';
require_once $root . '/Model/BO/ShiftBO.php';
require_once $root . '/Model/BO/FaceEmbeddingBO.php';
require_once $root . '/Model/BO/ScanHistoryBO.php';
if (!(new EmployeeBO() instanceof EmployeeBO) || !(new AccountBO() instanceof AccountBO) || !(new ShiftBO() instanceof ShiftBO)) {
    fwrite(STDERR, "BO construction failed without a DB connection.\n"); exit(1);
}
foreach (glob($root . '/Controller/*.php') as $controller) {
    $source = file_get_contents($controller);
    if (preg_match('/(?:Database::getConnection|\bPDO\b|->prepare\s*\()/i', $source)) {
        fwrite(STDERR, "SQL leaked into controller: $controller\n"); exit(1);
    }
}
$views = new RecursiveIteratorIterator(new RecursiveDirectoryIterator($root . '/View', FilesystemIterator::SKIP_DOTS));
foreach ($views as $view) {
    if (!$view->isFile() || $view->getExtension() !== 'php') { continue; }
    $source = file_get_contents($view->getPathname());
    if (preg_match('/(?:Database::getConnection|\bPDO\b|->prepare\s*\()/i', $source)) {
        fwrite(STDERR, "Persistence code leaked into View: {$view->getPathname()}\n"); exit(1);
    }
}
$requiredBusinessMethods = [
    EmployeeBO::class => ['createEmployeeWithAccount', 'updateEmployeeAccount', 'softDelete', 'restore', 'deleteIfUnreferenced'],
    ShiftBO::class => ['saveAssignment', 'bulkAssign', 'copyWeek', 'updateAssignmentShift', 'unassignAssignment'],
    FaceEmbeddingBO::class => ['replaceByEmployee'],
    ScanHistoryBO::class => ['create', 'createUnlessRecentDuplicate'],
];
foreach ($requiredBusinessMethods as $class => $methods) {
    foreach ($methods as $method) {
        if (!method_exists($class, $method)) {
            fwrite(STDERR, "Missing explicit BO operation: $class::$method\n"); exit(1);
        }
    }
}
if (!is_dir($root . '/AI/Recognition') || !is_dir($root . '/AI/Enrollment') || !is_dir($root . '/AI/Camera')) {
    fwrite(STDERR, "AI modules are not isolated under AI/.\n"); exit(1);
}
$employeeDao = file_get_contents($root . '/Model/DAO/EmployeeDAO.php');
if (strpos($employeeDao, 'prepare(') === false || strpos($employeeDao, 'Database::getConnection()') === false) {
    fwrite(STDERR, "Employee DAO does not own persistence operations.\n"); exit(1);
}
if (!is_file($root . '/View/employees/index.php') || !is_file($root . '/View/attendance/index.php') || !is_file($root . '/View/layouts/header.php')) {
    fwrite(STDERR, "Feature-based View layout is incomplete.\n"); exit(1);
}
if (strpos(file_get_contents($root . '/Model/Database/Database.php'), 'doan_chamcong_ai_finetuned_test') === false) {
    fwrite(STDERR, "Clone database guard is missing.\n"); exit(1);
}
echo "PASS: MVC file layout, BO construction, DAO persistence boundary, and clone DB guard\n";
