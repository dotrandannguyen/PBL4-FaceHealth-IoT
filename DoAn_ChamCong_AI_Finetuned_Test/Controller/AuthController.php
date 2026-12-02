<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/BO/AccountBO.php';
require_once __DIR__ . '/../Model/BO/EmployeeBO.php';
require_once __DIR__ . '/../Security/CsrfToken.php';

final class AuthController
{
    private AccountBO $accounts;

    public function __construct()
    {
        $this->accounts = new AccountBO();
    }

    public function showLogin(): void
    {
        if (isset($_SESSION['user_id'])) {
            $destination = ($_SESSION['is_admin'] ?? false) === true ? '/?action=dashboard' : '/?action=my';
            header('Location: ' . $destination, true, 302);
            return;
        }
        $this->renderLogin();
    }

    /**
     * Xác thực thông tin đăng nhập, tạo session mới và điều hướng theo vai trò.
     * CSRF được kiểm tra trước khi truy vấn tài khoản; mật khẩu không lưu trong session.
     */
    public function login(): void
    {
        if (!CsrfToken::isValid()) {
            http_response_code(400);
            $this->renderLogin('Phiên gửi biểu mẫu không hợp lệ. Vui lòng tải lại trang.');
            return;
        }

        $username = trim((string)($_POST['username'] ?? ''));
        $password = is_string($_POST['password'] ?? null) ? $_POST['password'] : '';

        if ($username === '' || strlen($username) > 50 || $password === '') {
            http_response_code(401);
            $this->renderLogin('Tên đăng nhập hoặc mật khẩu không đúng.', $username);
            return;
        }

        try {
            $user = $this->accounts->authenticate($username, $password);
        } catch (Throwable $exception) {
            error_log('Authentication lookup failed: ' . $exception->getMessage());
            http_response_code(500);
            $this->renderLogin('Không thể đăng nhập lúc này. Vui lòng thử lại sau.', $username);
            return;
        }

        if ($user === null) {
            http_response_code(401);
            $this->renderLogin('Tên đăng nhập hoặc mật khẩu không đúng.', $username);
            return;
        }

        if (!session_regenerate_id(true)) {
            http_response_code(500);
            $this->renderLogin('Không thể tạo phiên đăng nhập. Vui lòng thử lại.', $username);
            return;
        }

        $_SESSION['user_id'] = $user['user_id'];
        $_SESSION['username'] = $user['username'];
        $_SESSION['is_admin'] = ($user['is_admin'] ?? false) === true;
        $_SESSION['role'] = $user['role'];
        $_SESSION['display_name'] = $user['display_name'];
        if ($_SESSION['is_admin']) {
            unset($_SESSION['ma_nv'], $_SESSION['ma_vai_tro']);
        } else {
            $_SESSION['ma_nv'] = (int)$user['ma_nv'];
            $_SESSION['ma_vai_tro'] = (int)$user['role_id'];
        }
        CsrfToken::rotate();

        header('Location: ' . ($_SESSION['is_admin'] ? '/?action=dashboard' : '/?action=my'), true, 302);
        exit;
    }

    /** Hủy session/cookie sau khi xác minh CSRF và đưa người dùng về trang đăng nhập. */
    public function logout(): void
    {
        if (!CsrfToken::isValid()) {
            http_response_code(400);
            exit('Yêu cầu không hợp lệ.');
        }

        $_SESSION = [];
        $cookie = session_get_cookie_params();
        session_destroy();

        if (ini_get('session.use_cookies')) {
            setcookie(session_name(), '', [
                'expires' => time() - 42000,
                'path' => $cookie['path'] ?: '/',
                'domain' => $cookie['domain'],
                'secure' => $cookie['secure'],
                'httponly' => $cookie['httponly'],
                'samesite' => $cookie['samesite'] ?? 'Lax',
            ]);
        }

        header('Location: /?action=login', true, 303);
        exit;
    }

    /** Require the one database-backed Admin account; no employee identity is used. */
    public static function requireAdmin(): void
    {
        $accountId = filter_var(
            $_SESSION['user_id'] ?? null,
            FILTER_VALIDATE_INT,
            ['options' => ['min_range' => 1]]
        );
        if (!is_int($accountId)) {
            header('Location: /?action=login', true, 302);
            exit;
        }

        try {
            if (!(new AccountBO())->isAdminAccountActive($accountId)) {
                self::invalidateSession();
            }
        } catch (Throwable $exception) {
            error_log('Admin session status check failed: ' . $exception->getMessage());
            http_response_code(503);
            exit('Không thể xác minh phiên đăng nhập lúc này. Vui lòng thử lại.');
        }

        // Upgrade sessions issued by the old role-based login during migration.
        $_SESSION['is_admin'] = true;
        $_SESSION['role'] = 'Quản trị viên';
        $_SESSION['display_name'] = (string)($_SESSION['display_name'] ?? 'Quản trị viên');
        unset($_SESSION['ma_nv'], $_SESSION['ma_vai_tro']);
    }

    /** Validate either the standalone/legacy Admin session or a linked employee session. */
    public static function requireAuthenticated(): void
    {
        if (($_SESSION['is_admin'] ?? false) === true) {
            self::requireAdmin();
            return;
        }
        self::requireEmployee();
    }

    /** Require a live employee account and refresh its role/name from the database. */
    public static function requireEmployee(): void
    {
        $accountId = filter_var(
            $_SESSION['user_id'] ?? null,
            FILTER_VALIDATE_INT,
            ['options' => ['min_range' => 1]]
        );
        $employeeId = filter_var(
            $_SESSION['ma_nv'] ?? null,
            FILTER_VALIDATE_INT,
            ['options' => ['min_range' => 1]]
        );
        if (!is_int($accountId) || !is_int($employeeId) || (($_SESSION['is_admin'] ?? false) === true)) {
            header('Location: /?action=login', true, 302);
            exit;
        }

        try {
            $accounts = new AccountBO();
            if (!$accounts->isEmployeeAccountActive($accountId, $employeeId)) {
                self::invalidateSession();
            }
            $employee = (new EmployeeBO())->findById($employeeId);
            if ($employee === null) {
                self::invalidateSession();
            }
        } catch (Throwable $exception) {
            error_log('Employee session status check failed: ' . $exception->getMessage());
            http_response_code(503);
            exit('Không thể xác minh phiên đăng nhập lúc này. Vui lòng thử lại.');
        }

        $_SESSION['is_admin'] = false;
        $_SESSION['role'] = 'Nhân viên';
        $_SESSION['display_name'] = (string)$employee['HoTen'];
        $_SESSION['ma_nv'] = $employeeId;
        $_SESSION['ma_vai_tro'] = (int)$employee['MaVaiTro'];
    }

    private static function invalidateSession(): void
    {
        $_SESSION = [];
        if (session_status() === PHP_SESSION_ACTIVE) {
            session_destroy();
        }
        header('Location: /?action=login', true, 302);
        exit;
    }

    private function renderLogin(?string $loginError = null, string $loginUsername = ''): void
    {
        $csrfToken = CsrfToken::token();
        $authUser = isset($_SESSION['user_id']) ? [
            'display_name' => (string)($_SESSION['display_name'] ?? ''),
            'role' => (string)($_SESSION['role'] ?? ''),
        ] : null;
        $pageTitle = 'Đăng nhập';
        require __DIR__ . '/../View/auth/login.php';
    }
}


