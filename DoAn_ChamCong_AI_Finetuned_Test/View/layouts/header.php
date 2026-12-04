<?php
$authenticated = isset($_SESSION['user_id']);
$isAdminShell = $authenticated
    && ($_SESSION['is_admin'] ?? false) === true
    && ($pageTitle ?? '') !== 'Đăng nhập';
$activeAction = (string)($_GET['action'] ?? 'index');
$activeSection = (string)($_GET['section'] ?? '');
$displayName = (string)($_SESSION['display_name'] ?? '');
$role = (string)($_SESSION['role'] ?? '');
$csrfToken = (string)($_SESSION['employee_csrf_token'] ?? '');
$assetVersion = static fn(string $path): int => is_file(__DIR__ . '/../../' . $path) ? (int)filemtime(__DIR__ . '/../../' . $path) : 1;
?>
<!doctype html>
<html lang="vi">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <meta name="theme-color" content="#f6f7f9">
    <title><?= htmlspecialchars($pageTitle ?? 'PBL4 · Chấm công', ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></title>
    <link rel="icon" href="data:,">
    <link rel="stylesheet" href="/public/css/app.css?v=<?= $assetVersion('public/css/app.css') ?>">
</head>
<body class="<?= $isAdminShell ? 'admin-page' : (($pageTitle ?? '') === 'Đăng nhập' ? 'login-page' : 'account-page') ?>">
<?php if ($isAdminShell): ?>
<div class="admin-shell" id="admin-shell">
    <aside class="admin-sidebar" id="admin-sidebar" aria-label="Menu quản trị">
        <a class="sidebar-brand" href="/?action=dashboard" aria-label="Chấm công · Tổng quan">
            <span class="sidebar-brand-mark" aria-hidden="true">P</span>
            <span class="sidebar-brand-copy"><strong>Chấm công</strong></span>
        </a>
        <button class="sidebar-collapse-button" id="sidebar-collapse-button" type="button" aria-label="Thu gọn thanh điều hướng" aria-expanded="true" title="Thu gọn menu">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m14.5 5-7 7 7 7"/></svg>
        </button>
        <nav class="admin-nav" aria-label="Điều hướng chính">
            <span class="sidebar-group-label">VẬN HÀNH</span>
            <a class="sidebar-link <?= $activeAction === 'dashboard' ? 'is-active' : '' ?>" href="/?action=dashboard" <?= $activeAction === 'dashboard' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="5" rx="1.5"/><rect x="13.5" y="12.5" width="7" height="8" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/></svg><span>Tổng quan</span>
            </a>
            <a class="sidebar-link <?= $activeAction === 'attendance' ? 'is-active' : '' ?>" href="/?action=attendance" <?= $activeAction === 'attendance' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M7.5 3v4M16.5 3v4M4 9.5h16M8 13h3m-3 4h7"/></svg><span>Chấm công</span>
            </a>
            <span class="sidebar-group-label">NHÂN SỰ</span>
            <a class="sidebar-link <?= $activeAction === 'index' ? 'is-active' : '' ?>" href="/?action=index" <?= $activeAction === 'index' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3.5"/><path d="M2.8 20a6.2 6.2 0 0 1 12.4 0M16 5.5a3.5 3.5 0 0 1 0 6.8m1.2 2.2a5.7 5.7 0 0 1 4 5.5"/></svg><span>Nhân viên</span>
            </a>
            <a class="sidebar-link <?= $activeAction === 'shifts' && ($_GET['tab'] ?? 'assignments') === 'shifts' ? 'is-active' : '' ?>" href="/?action=shifts&amp;tab=shifts" <?= $activeAction === 'shifts' && ($_GET['tab'] ?? 'assignments') === 'shifts' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/></svg><span>Ca làm việc</span>
            </a>
            <a class="sidebar-link <?= $activeAction === 'shifts' && ($_GET['tab'] ?? 'assignments') !== 'shifts' ? 'is-active' : '' ?>" href="/?action=shifts&amp;tab=assignments" <?= $activeAction === 'shifts' && ($_GET['tab'] ?? 'assignments') !== 'shifts' ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 6.5h16M4 12h16M4 17.5h16M8 4v5m8 .5v5m-5 1.5v5"/></svg><span>Phân ca</span>
            </a>
            <span class="sidebar-group-label">KHÁC</span>
            <a class="sidebar-link <?= in_array($activeAction, ['monitoring', 'health'], true) ? 'is-active' : '' ?>" href="/?action=monitoring" <?= in_array($activeAction, ['monitoring', 'health'], true) ? 'aria-current="page"' : '' ?>>
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12h4l2.2-6 4.1 12 2.3-6H21"/></svg><span>Sức khỏe</span>
            </a>
        </nav>
        <div class="sidebar-bottom">
            <div class="sidebar-account-meta"><span class="sidebar-account-label">Quản trị viên</span></div>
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
            <div class="app-topbar-actions">
                <a class="kiosk-launch-link" href="/?action=man-hinh-cham-cong&amp;device_id=1" target="_blank" rel="noopener" aria-label="Mở màn hình chấm công trong tab mới với thiết bị TB001">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 10.5 21 7v10l-6-3.5M3 7.5h12v9H3z"/><path d="M6 4.5h6"/></svg>
                    <span>Mở màn hình chấm công</span>
                </a>
            </div>
        </header>
        <div class="admin-page-content" id="main-content">
<?php else: ?>
<header class="public-topbar">
    <a class="public-brand" href="/?action=login"><span class="sidebar-brand-mark" aria-hidden="true">P</span><span>Chấm công</span></a>
    <?php if ($authenticated && ($pageTitle ?? '') !== 'Đăng nhập'): ?>
        <div class="public-account"><span><?= htmlspecialchars($displayName, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></span><form method="post" action="/?action=logout"><input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>"><button class="logout-button" type="submit">Đăng xuất</button></form></div>
    <?php endif; ?>
</header>
<div class="account-page-content" id="main-content">
<?php endif; ?>
