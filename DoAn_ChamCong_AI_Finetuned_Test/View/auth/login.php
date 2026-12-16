<?php require __DIR__ . '/../layouts/header.php'; ?>
<main class="auth-container auth-layout">
    <div class="auth-brand-visual" aria-hidden="true">
        <div class="auth-brand-art">
            <svg viewBox="0 0 100 100" fill="none"><path d="M35 18H21a3 3 0 0 0-3 3v14m47-17h14a3 3 0 0 1 3 3v14M18 65v14a3 3 0 0 0 3 3h14m47-17v14a3 3 0 0 1-3 3H65" stroke="currentColor" stroke-width="3" stroke-linecap="round"/><circle cx="50" cy="50" r="20" stroke="currentColor" stroke-width="3"/><path d="m41 50 6 6 12-12" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>
        </div>
        <span>Chấm công AI</span>
    </div>
    <section class="form-panel auth-panel" aria-labelledby="login-title">
        <h1 id="login-title">Đăng nhập</h1>

        <?php if ($loginError !== null): ?>
            <div class="notice notice--error" role="alert"><?= htmlspecialchars($loginError, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></div>
        <?php endif; ?>

        <form class="employee-form" method="post" action="/?action=login">
            <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
            <div class="form-field">
                <label for="login-username">Tên đăng nhập</label>
                <input id="login-username" name="username" type="text" value="<?= htmlspecialchars($loginUsername, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>" maxlength="50" autocomplete="username" required autofocus>
            </div>
            <div class="form-field">
                <label for="login-password">Mật khẩu</label>
                <input id="login-password" name="password" type="password" autocomplete="current-password" required>
            </div>
            <button class="button button--primary auth-submit" type="submit">Đăng nhập</button>
        </form>
    </section>
</main>
<?php require __DIR__ . '/../layouts/footer.php'; ?>

