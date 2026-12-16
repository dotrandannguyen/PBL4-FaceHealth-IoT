<?php
$authenticated = isset($_SESSION['user_id']);
$isAdminShell = $authenticated
    && ($_SESSION['is_admin'] ?? false) === true
    && ($pageTitle ?? '') !== 'Đăng nhập';
$activeAction = (string)($_GET['action'] ?? 'index');
$isEmployeeShell = $authenticated && ($_SESSION['is_admin'] ?? false) !== true && in_array($activeAction, ['my', 'leave'], true);
$employeeHeaderId = filter_var($_SESSION['ma_nv'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
$employeeTabs = [
    'today' => ['Hôm nay', '<rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M7.5 3v4M16.5 3v4M4 9.5h16m-12 5h4"/>'],
    'history' => ['Lịch sử', '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>'],
    'monitoring' => ['Sức khỏe', '<path d="M3 12h4l2.2-6 4.1 12 2.3-6H21"/>'],
];
$activeSection = (string)($_GET['section'] ?? '');
$displayName = (string)($_SESSION['display_name'] ?? '');
$role = (string)($_SESSION['role'] ?? '');
$adminTopbarTitle = !$isAdminShell ? null : match ($activeAction) {
    'monthly_attendance' => (string)$pageTitle,
    'attendance' => (string)($pageTitle ?? 'Chấm công'),
    'shifts' => (($_GET['tab'] ?? 'assignments') === 'shifts' ? 'Ca làm việc' : 'Phân ca'),
    'monitoring' => 'Sức khỏe',
    default => null,
};
$adminTopbarTitle ??= match ($activeAction) {
    'index' => 'Nhân viên',
    'create' => 'Thêm nhân viên',
    'edit' => 'Sửa nhân viên',
    'devices' => 'Thiết bị',
    'leave' => $isAdminShell ? 'Nghỉ & yêu cầu' : 'Yêu cầu của tôi',
    default => null,
};
$adminInitials = (static function (string $name): string {
    $parts = preg_split('/\s+/u', trim($name)) ?: [];
    $last = (string)end($parts);
    return $last === '' ? 'A' : mb_strtoupper(mb_substr($last, 0, 1, 'UTF-8'), 'UTF-8');
})($displayName !== '' ? $displayName : 'Admin');
$weekdayNames = ['Chủ nhật', 'Thứ hai', 'Thứ ba', 'Thứ tư', 'Thứ năm', 'Thứ sáu', 'Thứ bảy'];
$todayLabel = $weekdayNames[(int)date('w')] . ', ' . date('d/m/Y');
$csrfToken = (string)($_SESSION['employee_csrf_token'] ?? '');
$assetVersion = static fn(string $path): int => is_file(__DIR__ . '/../../' . $path) ? (int)filemtime(__DIR__ . '/../../' . $path) : 1;
?>
<!doctype html>
<html lang="vi">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="theme-color" content="#0f172a">
    <title><?= htmlspecialchars($pageTitle ?? 'PBL4 · Chấm công', ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></title>
    <link rel="icon" href="data:,">
    <link rel="stylesheet" href="/public/css/app.css?v=<?= $assetVersion('public/css/app.css') ?>">
    <link rel="stylesheet" href="/public/css/theme.css?v=<?= $assetVersion('public/css/theme.css') ?>">
    <link rel="stylesheet" href="/public/css/pbl4-design.css?v=<?= $assetVersion('public/css/pbl4-design.css') ?>">
    <?php if ($activeAction === 'leave'): ?>
    <link rel="stylesheet" href="/public/css/leave.css?v=<?= $assetVersion('public/css/leave.css') ?>">
    <?php endif; ?>
</head>
<body class="<?= $isAdminShell ? 'admin-page' : ($isEmployeeShell ? 'employee-page' : (($pageTitle ?? '') === 'Đăng nhập' ? 'login-page' : 'account-page')) ?>">
<?php if ($isAdminShell || $isEmployeeShell): ?>
<div class="admin-shell<?= $isEmployeeShell ? ' employee-shell' : '' ?>" id="admin-shell">
    <aside class="admin-sidebar" id="admin-sidebar" aria-label="<?= $isAdminShell ? 'Menu quản trị' : 'Menu nhân viên' ?>">
        <a class="sidebar-brand" href="<?= $isAdminShell ? '/?action=dashboard' : '/?action=my&amp;tab=today' ?>" aria-label="Chấm công AI">
            <span class="sidebar-brand-mark" aria-hidden="true">P</span>
            <span class="sidebar-brand-copy"><strong>Chấm công AI</strong></span>
        </a>
        <button class="sidebar-collapse-button" id="sidebar-collapse-button" type="button" aria-label="Thu gọn thanh điều hướng" aria-expanded="true" title="Thu gọn menu">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14.5 5-7 7 7 7"/></svg>
        </button>
        <nav class="admin-nav" aria-label="Điều hướng chính">
            <?php if ($isAdminShell): ?>
            <a class="sidebar-link <?= $activeAction === 'dashboard' ? 'is-active' : '' ?>" href="/?action=dashboard" <?= $activeAction === 'dashboard' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="5" rx="1.5"/><rect x="13.5" y="12.5" width="7" height="8" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/></svg><span>Tổng quan</span>
            </a>
            <a class="sidebar-link <?= $activeAction === 'attendance' ? 'is-active' : '' ?>" href="/?action=attendance" <?= $activeAction === 'attendance' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M7.5 3v4M16.5 3v4M4 9.5h16M8 13h3m-3 4h7"/></svg><span>Chấm công</span>
            </a>
            <a class="sidebar-link <?= $activeAction === 'monthly_attendance' ? 'is-active' : '' ?>" href="/?action=monthly_attendance" <?= $activeAction === 'monthly_attendance' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="5" width="16" height="15" rx="2"/><path d="M8 3v4m8-4v4M4 9h16m-12 7v-3m4 3v-4m4 4v-2"/></svg><span>Tổng hợp công tháng</span>
            </a>
            <a class="sidebar-link <?= $activeAction === 'index' ? 'is-active' : '' ?>" href="/?action=index" <?= $activeAction === 'index' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3.5"/><path d="M2.8 20a6.2 6.2 0 0 1 12.4 0M16 5.5a3.5 3.5 0 0 1 0 6.8m1.2 2.2a5.7 5.7 0 0 1 4 5.5"/></svg><span>Nhân viên</span>
            </a>
            <a class="sidebar-link <?= $activeAction === 'shifts' && ($_GET['tab'] ?? 'assignments') === 'shifts' ? 'is-active' : '' ?>" href="/?action=shifts&amp;tab=shifts" <?= $activeAction === 'shifts' && ($_GET['tab'] ?? 'assignments') === 'shifts' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/></svg><span>Ca làm việc</span>
            </a>
            <a class="sidebar-link <?= $activeAction === 'shifts' && ($_GET['tab'] ?? 'assignments') !== 'shifts' ? 'is-active' : '' ?>" href="/?action=shifts&amp;tab=assignments" <?= $activeAction === 'shifts' && ($_GET['tab'] ?? 'assignments') !== 'shifts' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6.5h16M4 12h16M4 17.5h16M8 4v5m8 .5v5m-5 1.5v5"/></svg><span>Phân ca</span>
            </a>
            <a class="sidebar-link <?= in_array($activeAction, ['monitoring', 'health'], true) ? 'is-active' : '' ?>" href="/?action=monitoring" <?= in_array($activeAction, ['monitoring', 'health'], true) ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12h4l2.2-6 4.1 12 2.3-6H21"/></svg><span>Sức khỏe</span>
            </a>
            <?php else: foreach ($employeeTabs as $tabKey => [$tabLabel, $tabIcon]): $tabIsActive = $activeAction === 'my' && ($activeTab ?? 'today') === $tabKey; ?>
            <a class="sidebar-link<?= $tabIsActive ? ' is-active' : '' ?>" href="/?action=my&amp;tab=<?= $tabKey ?>" aria-label="<?= htmlspecialchars($tabLabel, ENT_QUOTES, 'UTF-8') ?>" <?= $tabIsActive ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><?= $tabIcon ?></svg><span><?= htmlspecialchars($tabLabel, ENT_QUOTES, 'UTF-8') ?></span>
            </a>
            <?php endforeach; endif; ?>
            <a class="sidebar-link<?= $activeAction === 'leave' ? ' is-active' : '' ?>" href="/?action=leave&amp;tab=requests" <?= $activeAction === 'leave' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 3v4m8-4v4M4 9h16m-11 5 2 2 4-4"/></svg><span><?= $isAdminShell ? 'Nghỉ &amp; yêu cầu' : 'Yêu cầu của tôi' ?></span>
            </a>
        </nav>
        <div class="sidebar-bottom">
            <?php if ($isAdminShell): ?>
            <div class="sidebar-account-meta"><span class="sidebar-avatar" aria-hidden="true"><?= htmlspecialchars($adminInitials, ENT_QUOTES, 'UTF-8') ?></span><span class="sidebar-account-text"><?php if ($displayName !== '' && $displayName !== 'Quản trị viên'): ?><strong><?= htmlspecialchars($displayName, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></strong><?php endif; ?><span class="sidebar-account-label">Quản trị viên</span></span></div>
            <?php endif; ?>
            <form class="logout-form" method="post" action="/?action=logout">
                <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                <button class="logout-button sidebar-logout-button" type="submit" aria-label="Đăng xuất" title="Đăng xuất">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M10 17l5-5-5-5M15 12H3m9-8h6a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-6"/></svg>
                    <span>Đăng xuất</span>
                </button>
            </form>
        </div>
    </aside>
    <button class="sidebar-overlay" id="sidebar-overlay" type="button" aria-label="Đóng menu" tabindex="-1"></button>
    <div class="admin-content">
        <header class="app-topbar">
            <button class="mobile-menu-button" id="mobile-menu-button" type="button" aria-label="Mở menu" aria-expanded="false">
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16"/></svg>
            </button>
            <?php if ($adminTopbarTitle !== null): ?><div class="topbar-heading-block"><span class="topbar-page-title"><?= htmlspecialchars($adminTopbarTitle, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></span></div><?php endif; ?>
            <div class="app-topbar-actions">
                <?php if ($isEmployeeShell): ?>
                    <div class="public-account employee-topbar-account">
                        <?php if (is_int($employeeHeaderId)): ?><strong><?= 'NV' . str_pad((string)$employeeHeaderId, 3, '0', STR_PAD_LEFT) ?></strong><?php endif; ?>
                        <span><?= htmlspecialchars($displayName, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></span>
                    </div>
                <?php else: ?>
                <a class="kiosk-launch-link" href="/?action=man-hinh-cham-cong&amp;device_id=1" target="_blank" rel="noopener" aria-label="Mở màn hình chấm công trong tab mới với thiết bị TB001">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 10.5 21 7v10l-6-3.5M3 7.5h12v9H3z"/><path d="M6 4.5h6"/></svg>
                    <span>Mở màn hình chấm công</span>
                </a>
                <?php endif; ?>
            </div>
        </header>
        <div class="admin-page-content" id="main-content">
<?php else: ?>
<header class="public-topbar">
    <a class="public-brand" href="/?action=login"><span class="sidebar-brand-mark" aria-hidden="true">P</span><span>Chấm công</span></a>
    <?php if ($authenticated && ($pageTitle ?? '') !== 'Đăng nhập'): ?>
        <div class="public-account"><span><?php $employeeHeaderId = filter_var($_SESSION['ma_nv'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]); if (is_int($employeeHeaderId) && ($_SESSION['is_admin'] ?? false) !== true): ?><strong><?= 'NV' . str_pad((string)$employeeHeaderId, 3, '0', STR_PAD_LEFT) ?></strong> &middot; <?php endif; ?><?= htmlspecialchars($displayName, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></span><form method="post" action="/?action=logout"><input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>"><button class="logout-button" type="submit">Đăng xuất</button></form></div>
    <?php endif; ?>
</header>
<div class="account-page-content" id="main-content">
<?php endif; ?>
