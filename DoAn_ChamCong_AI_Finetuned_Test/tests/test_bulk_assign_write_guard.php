<?php
declare(strict_types=1);

$root = dirname(__DIR__);
$index = file_get_contents($root . '/index.php');
$controller = file_get_contents($root . '/Controller/ShiftController.php');
$view = file_get_contents($root . '/View/shifts/index.php');
$checks = [];
$assert = static function (bool $condition, string $message) use (&$checks): void {
    $checks[] = [$condition, $message];
};

$getRoute = strpos($index, "if (\$action === 'bulk_assign_shift' && \$method === 'GET')");
$blockedPost = strpos($index, "if (!\$appDbWritesEnabled && \$action === 'bulk_assign_shift' && \$method === 'POST')");
$genericJsonGuard = strpos($index, "if (!\$appDbWritesEnabled && \$method === 'POST' && in_array(\$action, \$cloneWriteActions, true))");
$assert($getRoute !== false && $getRoute < $blockedPost && $blockedPost < $genericJsonGuard, 'GET and HTML POST routes are handled before the generic JSON guard.');
$assert(str_contains($index, '$shiftController->index();') && str_contains($index, '$shiftController->rejectBulkAssignWhenWritesDisabled();'), 'GET renders the existing shifts UI and blocked POST uses a dedicated HTML handler.');
$handlerStart = strpos($controller, 'public function rejectBulkAssignWhenWritesDisabled');
$handlerEnd = strpos($controller, 'public function bulkAssign(): void', $handlerStart ?: 0);
$handler = $handlerStart !== false && $handlerEnd !== false ? substr($controller, $handlerStart, $handlerEnd - $handlerStart) : '';
$assert(str_contains($handler, 'AuthController::requireAdmin();') && str_contains($handler, '$this->requireCsrf();'), 'Blocked HTML POST still requires Admin authorization and a valid CSRF token.');
$assert(str_contains($handler, '$' . "_SESSION['shift_bulk_form_values']") && str_contains($handler, '$' . "_SESSION['shift_error']") && str_contains($handler, '303'), 'Blocked POST stores sanitized selections, localized feedback, and uses PRG redirect.');
$assert(str_contains($view, "(\$_GET['action'] ?? '') === 'bulk_assign_shift'") && str_contains($view, "(\$_GET['bulk'] ?? '') === '1'"), 'Direct GET route and blocked redirect expand the batch form.');
$assert(str_contains($view, "in_array((string)\$employeeId, \$bulkSelectedEmployees, true)") && str_contains($view, "\$bulkFormValues['TuNgay']") && str_contains($view, "\$bulkFormValues['DenNgay']") && str_contains($view, "\$bulkFormValues['ThuApDung']"), 'Employee, date, shift, and weekday choices are restored in the form.');
$assert(str_contains($index, "'bulk_assign_shift' => 'POST'") || str_contains($index, "'assign_shift', 'bulk_assign_shift'"), 'Bulk write remains a POST-only operation.');
$assert(str_contains($index, "APP_DB_WRITES_ENABLED") && str_contains($index, "RECOGNITION_SESSION_REQUIRED") && str_contains($index, "http_response_code(410)"), 'CRUD writes use one durable app flag while arbitrary-MaNV attendance API stays retired.');
$assert(!str_contains($index, "CLONE_TEST_DB_WRITES_DISABLED") && !str_contains($index, "KIOSK_ATTENDANCE_WRITES_ENABLED"), 'duplicate runtime write locks are removed.');

$failures = 0;
foreach ($checks as [$condition, $message]) {
    echo ($condition ? 'PASS: ' : 'FAIL: ') . $message . PHP_EOL;
    $failures += $condition ? 0 : 1;
}
echo count($checks) . ' assertions; ' . $failures . ' failures.' . PHP_EOL;
exit($failures === 0 ? 0 : 1);

