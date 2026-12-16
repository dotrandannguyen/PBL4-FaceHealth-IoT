<?php
declare(strict_types=1);

$_SESSION = [
    'user_id' => 1,
    'is_admin' => true,
    'display_name' => 'Admin UI fixture',
    'role' => 'Admin',
    'employee_csrf_token' => 'csrf-fixture-token',
];
$_GET = ['action' => 'index'];
$employees = [
    ['MaNV' => 41, 'HoTen' => 'Nhân viên chưa đăng ký', 'FaceEmbeddingCount' => 0, 'DaXoa' => 0],
    ['MaNV' => 42, 'HoTen' => 'Nhân viên đã đăng ký', 'FaceEmbeddingCount' => 5, 'DaXoa' => 0],
];
$inactiveEmployees = [
    ['MaNV' => 43, 'HoTen' => 'Nhân viên đã nghỉ', 'FaceEmbeddingCount' => 2, 'DaXoa' => 1],
];
$successMessage = $deleteWarningMessage = $deleteErrorMessage = $error = null;
$csrfToken = 'csrf-fixture-token';
ob_start();
require __DIR__ . '/../View/employees/index.php';
$html = (string)ob_get_clean();

$failures = [];
$nav = '';
if (preg_match('/<nav class="admin-nav".*?<\/nav>/s', $html, $match)) $nav = $match[0];
if ($nav === '') $failures[] = 'Admin navigation did not render';
preg_match_all('/<a[^>]+href="([^"]+)"/', $nav, $links);
if (count($links[1]) !== count(array_unique($links[1]))) $failures[] = 'Sidebar links must not duplicate one another';
foreach (['Tổng quan', 'Chấm công', 'Nhân viên', 'Ca làm việc', 'Phân ca', 'Sức khỏe', 'Tổng hợp công tháng', 'Nghỉ &amp; yêu cầu'] as $label) {
    if (!str_contains($nav, $label)) $failures[] = "Sidebar link missing: {$label}";
}
if (str_contains($html, 'topbar-breadcrumb')) $failures[] = 'Redundant header breadcrumb must not render';
if (substr_count($html, 'class="topbar-page-title"') !== 1) $failures[] = 'Page title must render exactly once in the top bar';
if (substr_count($html, 'Quản trị viên') !== 1) $failures[] = 'Admin label must render exactly once';
if (str_contains($nav, 'Enrollment') || str_contains($nav, 'Thiết bị') || str_contains($nav, 'action=devices')) {
    $failures[] = 'Removed Enrollment/Devices link still appears in sidebar';
}
if (!str_contains($html, 'employee-action-menu')) $failures[] = 'Compact action dropdown did not render';
if (!str_contains($html, '/?action=edit&amp;id=41#face-management')) $failures[] = 'Unregistered employee enrollment action lacks its MaNV route';
if (!str_contains($html, 'Đăng ký khuôn mặt')) $failures[] = 'Register-face label missing';
if (!str_contains($html, '/?action=edit&amp;id=42#face-management')) $failures[] = 'Registered employee update-face action lacks its MaNV route';
if (!str_contains($html, 'Cập nhật khuôn mặt')) $failures[] = 'Update-face label missing';
foreach (['/?action=soft_delete_employee', '/?action=delete_employee', '/?action=restore_employee'] as $route) {
    if (!str_contains($html, $route)) $failures[] = "Existing protected action route missing: {$route}";
}
if (!str_contains($html, 'csrf-fixture-token')) $failures[] = 'CSRF tokens missing from employee action forms';
if (!str_contains($html, 'Chuyển nhân viên này sang trạng thái nghỉ việc?')) $failures[] = 'Soft-delete confirmation missing';
if (!str_contains($html, 'không thể hoàn tác')) $failures[] = 'Permanent-delete confirmation missing';
if (substr_count($html, 'class="employee-row"') !== 3) $failures[] = 'Fixture employee rows unexpectedly duplicated or omitted';

if ($failures !== []) {
    fwrite(STDERR, "FAIL: " . implode('; ', $failures) . "\n");
    exit(1);
}
fwrite(STDOUT, "PASS: sidebar, per-employee registration/update links, action routes, CSRF, confirmations, and single-list rendering\n");