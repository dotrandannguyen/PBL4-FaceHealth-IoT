<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/Environment.php';
ProjectEnvironment::loadFile(dirname(__DIR__) . '/.env');
require_once __DIR__ . '/../Model/Database.php';
require_once __DIR__ . '/../Controller/AuthController.php';
require_once __DIR__ . '/../Controller/DashboardController.php';
require_once __DIR__ . '/../Controller/EmployeeController.php';
require_once __DIR__ . '/../Controller/ShiftController.php';
require_once __DIR__ . '/../Controller/AttendanceController.php';
require_once __DIR__ . '/../Controller/MonitoringController.php';

$pdo = Database::getConnection();
if ((string)$pdo->query('SELECT DATABASE()')->fetchColumn() !== 'doan_chamcong_ai_finetuned_test'
    || (int)$pdo->query('SELECT @@port')->fetchColumn() !== 3306) {
    throw new RuntimeException('Refusing admin page integration outside the XAMPP clone database.');
}
$adminId = (int)$pdo->query("SELECT tk.MaTK FROM TaiKhoan tk JOIN NhanVien nv ON nv.MaNV=tk.MaNV JOIN VaiTro vt ON vt.MaVaiTro=nv.MaVaiTro WHERE vt.TenVaiTro='Quản trị viên' ORDER BY tk.MaTK LIMIT 1")->fetchColumn();
if ($adminId < 1) { throw new RuntimeException('Clone Admin account is unavailable.'); }

$checks = 0;
$assert = static function (bool $condition, string $message) use (&$checks): void {
    $checks++;
    if (!$condition) { throw new RuntimeException($message); }
};
$render = static function (callable $action): array {
    http_response_code(200);
    ob_start();
    try {
        $action();
        return ['status' => http_response_code(), 'html' => (string)ob_get_contents()];
    } finally {
        ob_end_clean();
    }
};

$_SESSION = [];
$login = $render(static fn() => (new AuthController())->showLogin());
$assert($login['status'] === 200 && str_contains($login['html'], 'Đăng nhập'), 'Unauthenticated login view renders.');
$assert(!str_contains($login['html'], 'Đăng xuất'), 'Unauthenticated login view has no admin logout menu.');

$_SESSION = ['user_id' => $adminId, 'is_admin' => true];
$pages = [
    'dashboard' => [static fn() => (new DashboardController())->index(), 'Tổng quan'],
    'employees' => [static fn() => (new EmployeeController())->index(), 'Nhân viên'],
    'shifts' => [static fn() => (new ShiftController())->index(), 'Phân ca'],
    'attendance' => [static fn() => (new AttendanceController())->index(), 'Chấm công'],
    'health' => [static fn() => (new MonitoringController())->index(), 'Sức khỏe'],
];
foreach ($pages as $name => [$action, $expectedTitle]) {
    $_GET = [];
    $page = $render($action);
    $assert($page['status'] === 200, $name . ' controller renders with HTTP 200.');
    $assert(str_contains($page['html'], $expectedTitle), $name . ' page contains its title.');
}

echo "PASS: {$checks} read-only clone Admin page assertions (login, dashboard, employees, shifts, attendance, health).\n";
