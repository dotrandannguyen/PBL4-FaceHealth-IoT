<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/Environment.php';
ProjectEnvironment::loadFile(dirname(__DIR__) . '/.env');
require_once __DIR__ . '/../Model/Database.php';
require_once __DIR__ . '/../Model/BO/AccountBO.php';
require_once __DIR__ . '/../Model/BO/EmployeeBO.php';
require_once __DIR__ . '/../Controller/AuthController.php';
require_once __DIR__ . '/../Controller/MyController.php';

$pdo = Database::getConnection();
$databaseName = (string)$pdo->query('SELECT DATABASE()')->fetchColumn();
if ($databaseName !== 'doan_chamcong_ai_finetuned_test') {
    throw new RuntimeException('Refusing integration test outside the clone database allowlist.');
}

$assertions = 0;
$assert = static function (bool $condition, string $message) use (&$assertions): void {
    $assertions++;
    if (!$condition) {
        throw new RuntimeException('FAIL: ' . $message);
    }
};

$roleStatement = $pdo->prepare('SELECT MaVaiTro FROM VaiTro WHERE TenVaiTro = :role_name');
$roleStatement->execute(['role_name' => 'Nhân viên']);
$employeeRoleIds = array_map('intval', $roleStatement->fetchAll(PDO::FETCH_COLUMN));
if (count($employeeRoleIds) !== 1 || $employeeRoleIds[0] < 1) {
    throw new RuntimeException('Clone must contain exactly one Nhân viên role.');
}
$roleId = $employeeRoleIds[0];
$adminCountBefore = (int)$pdo->query(<<<'SQL'
    SELECT COUNT(*)
    FROM TaiKhoan tk
    INNER JOIN NhanVien nv ON nv.MaNV = tk.MaNV
    INNER JOIN VaiTro vt ON vt.MaVaiTro = nv.MaVaiTro
    WHERE vt.TenVaiTro = 'Quản trị viên'
    SQL)->fetchColumn();

$oldSession = $_SESSION ?? null;
$oldGet = $_GET ?? [];
try {
    $pdo->beginTransaction();
    $username = 'codex.employee.' . bin2hex(random_bytes(6));
    $employees = new EmployeeBO($pdo);
    $accounts = new AccountBO($pdo);
    $employeeId = $employees->createEmployeeWithAccount(
        'PBL4 Account Integration Fixture',
        $username,
        password_hash('fixture-test-password', PASSWORD_DEFAULT)
    );
    $user = $accounts->authenticate($username, 'fixture-test-password');
    $assert($user !== null, 'employee login query works against the live clone schema');
    $assert(($user['is_admin'] ?? true) === false, 'live clone employee login does not grant Admin');
    $assert((int)($user['ma_nv'] ?? 0) === $employeeId && (int)($user['role_id'] ?? 0) === $roleId, 'login returns the exact clone employee identity/role');
    $assert($accounts->authenticate($username, 'wrong-password') === null, 'live clone rejects wrong password');
    $assert($accounts->isEmployeeAccountActive((int)$user['user_id'], $employeeId), 'live clone session binding is valid for the linked account');
    $assert(!$accounts->isEmployeeAccountActive((int)$user['user_id'], $employeeId + 1000000), 'live clone session binding rejects a different employee id');

    $updatedUsername = $username . '.updated';
    $employees->updateEmployeeAccount(
        $employeeId,
        'PBL4 Account Integration Fixture Updated',
        $updatedUsername,
        password_hash('fixture-updated-password', PASSWORD_DEFAULT)
    );
    $assert($accounts->authenticate($username, 'fixture-test-password') === null, 'updated account no longer accepts old credentials');
    $updatedUser = $accounts->authenticate($updatedUsername, 'fixture-updated-password');
    $assert($updatedUser !== null && (int)$updatedUser['ma_nv'] === $employeeId, 'updated credentials remain linked to the same employee');
    $employees->updateEmployeeAccount($employeeId, 'PBL4 Account Integration Fixture Updated', $updatedUsername, null);
    $assert($accounts->authenticate($updatedUsername, 'fixture-updated-password') !== null, 'empty password update preserves the existing password hash');

    if (session_status() !== PHP_SESSION_ACTIVE) {
        session_start();
    }
    $_SESSION = [
        'user_id' => (int)$user['user_id'],
        'username' => $username,
        'is_admin' => false,
        'role' => 'Nhân viên',
        'display_name' => (string)$user['display_name'],
        'ma_nv' => $employeeId,
        'ma_vai_tro' => $roleId,
    ];
    $_GET = ['action' => 'my', 'tab' => 'today'];
    ob_start();
    (new MyController())->index();
    $selfServiceHtml = (string)ob_get_clean();
    $assert(str_contains($selfServiceHtml, 'Trang của tôi'), 'employee can render the self-service page');
    $assert(str_contains($selfServiceHtml, 'PBL4 Account Integration Fixture Updated'), 'self-service page uses the session employee profile');
    $assert(!str_contains($selfServiceHtml, 'admin-sidebar'), 'employee self-service does not render Admin navigation');

    $adminCountDuring = (int)$pdo->query(<<<'SQL'
        SELECT COUNT(*)
        FROM TaiKhoan tk
        INNER JOIN NhanVien nv ON nv.MaNV = tk.MaNV
        INNER JOIN VaiTro vt ON vt.MaVaiTro = nv.MaVaiTro
        WHERE vt.TenVaiTro = 'Quản trị viên'
        SQL)->fetchColumn();
    $assert($adminCountDuring === $adminCountBefore, 'creating a clone employee login leaves Admin account count unchanged');
} finally {
    if ($pdo->inTransaction()) {
        $pdo->rollBack();
    }
    $_GET = $oldGet;
    if (is_array($oldSession)) {
        $_SESSION = $oldSession;
    } else {
        $_SESSION = [];
    }
}

echo "PASS: {$assertions} live clone employee login/self-service assertions; fixture transaction rolled back.\n";

