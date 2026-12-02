<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/EmployeeDAO.php';
require_once __DIR__ . '/../DAO/AccountDAO.php';
require_once __DIR__ . '/../EmployeeModel.php';
require_once __DIR__ . '/../Bean/Employee.php';

/** Employee business operations. DAO remains responsible for atomic persistence. */
final class EmployeeBO extends DataBO
{
    private ?PDO $connection;
    private ?AccountDAO $accountDao = null;

    public const DELETE_NOT_FOUND = EmployeeDAO::DELETE_NOT_FOUND;
    public const DELETE_FACE_REGISTERED = EmployeeDAO::DELETE_FACE_REGISTERED;
    public const DELETE_HAS_RELATED_DATA = EmployeeDAO::DELETE_HAS_RELATED_DATA;

    protected static function daoClass(): string { return EmployeeDAO::class; }

    public function __construct(mixed $connection = null, mixed ...$dependencies)
    {
        parent::__construct($connection, ...$dependencies);
        $this->connection = $connection instanceof PDO ? $connection : null;
        if ($connection instanceof PDO) {
            $this->accountDao = new AccountDAO($connection);
        }
    }

    public function findById(int $employeeId): ?array
    {
        $this->requirePositiveId($employeeId);
        $row = $this->dao->findById($employeeId);
        return $row === null ? null : Employee::fromRow($row)->toArray();
    }

    public function findAll(): array
    {
        return array_map(static fn(array $row): array => Employee::fromRow($row)->toArray(), $this->dao->findAll());
    }

    public function findInactive(): array
    {
        return array_map(static fn(array $row): array => Employee::fromRow($row)->toArray(), $this->dao->findInactive());
    }

    public function createEmployee(string $name): int
    {
        $name = $this->validateName($name);
        if (!$this->dao instanceof EmployeeDAO) {
            return $this->dao->createEmployee($name);
        }
        return $this->transactional(function () use ($name): int {
            $roleId = $this->dao->employeeRoleIdForEmployee();
            return $this->dao->insertEmployeeRecord($name, $roleId);
        });
    }

    public function createEmployeeWithAccount(string $name, string $username, string $passwordHash): int
    {
        $name = $this->validateName($name);
        $username = $this->validateUsername($username);
        $this->requirePasswordHash($passwordHash);
        if (!$this->dao instanceof EmployeeDAO) {
            return $this->dao->createEmployeeWithAccount($name, $username, $passwordHash);
        }
        return $this->transactional(function () use ($name, $username, $passwordHash): int {
            $accounts = $this->accounts();
            if ($accounts->usernameExists($username)) {
                throw new DomainException('Username is already in use.');
            }
            $roleId = $this->dao->employeeRoleIdForEmployee();
            $employeeId = $this->dao->insertEmployeeRecord($name, $roleId);
            $accounts->createForEmployee($employeeId, $username, $passwordHash);
            return $employeeId;
        });
    }

    public function updateEmployee(int $employeeId, string $name): void
    {
        $this->requirePositiveId($employeeId);
        $name = $this->validateName($name);
        if (!$this->dao instanceof EmployeeDAO) {
            $this->dao->updateEmployee($employeeId, $name);
            return;
        }
        $this->transactional(function () use ($employeeId, $name): void {
            $this->dao->updateEmployeeRecord($employeeId, $name, $this->dao->employeeRoleIdForEmployee());
        });
    }

    public function updateEmployeeAccount(int $employeeId, string $name, string $username, ?string $passwordHash): void
    {
        $this->requirePositiveId($employeeId);
        $username = $this->validateUsername($username);
        if ($passwordHash !== null) {
            $this->requirePasswordHash($passwordHash);
        }
        $name = $this->validateName($name);
        if (!$this->dao instanceof EmployeeDAO) {
            $this->dao->updateEmployeeAccount($employeeId, $name, $username, $passwordHash);
            return;
        }
        $this->transactional(function () use ($employeeId, $name, $username, $passwordHash): void {
            $accounts = $this->accounts();
            if ($accounts->usernameExists($username, $employeeId)) {
                throw new DomainException('Username is already in use.');
            }
            $this->dao->updateEmployeeRecord($employeeId, $name, $this->dao->employeeRoleIdForEmployee());
            if ($accounts->findForEmployee($employeeId) === null) {
                if ($passwordHash === null) {
                    throw new DomainException('A password is required when creating an employee login account.');
                }
                $accounts->createForEmployee($employeeId, $username, $passwordHash);
            } else {
                $accounts->updateForEmployee($employeeId, $username, $passwordHash);
            }
        });
    }

    public function softDelete(int $employeeId): ?bool
    {
        $this->requirePositiveId($employeeId);
        return $this->dao->softDelete($employeeId);
    }

    public function restore(int $employeeId): ?bool
    {
        $this->requirePositiveId($employeeId);
        return $this->dao->restore($employeeId);
    }

    public function deleteIfUnreferenced(int $employeeId): string
    {
        $this->requirePositiveId($employeeId);
        return $this->dao->deleteIfUnreferenced($employeeId);
    }

    private function validateName(string $name): string
    {
        $name = trim($name);
        $length = preg_match_all('/./us', $name);
        if ($name === '' || $length === false || $length > 100) {
            throw new InvalidArgumentException('Họ tên phải có từ 1 đến 100 ký tự hợp lệ.');
        }
        return $name;
    }

    private function validateUsername(string $username): string
    {
        $username = trim($username);
        if ($username === '' || strlen($username) > 100 || preg_match('/[\x00-\x1F\x7F]/', $username)) {
            throw new InvalidArgumentException('Tên đăng nhập không hợp lệ.');
        }
        return $username;
    }

    private function requirePasswordHash(string $passwordHash): void
    {
        $info = password_get_info($passwordHash);
        if ($passwordHash === '' || ($info['algoName'] ?? 'unknown') === 'unknown') {
            throw new InvalidArgumentException('Mật khẩu phải được băm an toàn trước khi lưu.');
        }
    }

    private function requirePositiveId(int $employeeId): void
    {
        if ($employeeId < 1) {
            throw new InvalidArgumentException('Mã nhân viên phải là số nguyên dương.');
        }
    }

    private function accounts(): AccountDAO
    {
        if ($this->accountDao !== null) {
            return $this->accountDao;
        }
        $this->connection ??= Database::getConnection();
        return $this->accountDao = new AccountDAO($this->connection);
    }

    private function transactional(callable $operation): mixed
    {
        $this->connection ??= Database::getConnection();
        $ownsTransaction = !$this->connection->inTransaction();
        if ($ownsTransaction) {
            $this->connection->beginTransaction();
        }
        try {
            $result = $operation();
            if ($ownsTransaction) {
                $this->connection->commit();
            }
            return $result;
        } catch (Throwable $exception) {
            if ($ownsTransaction && $this->connection->inTransaction()) {
                $this->connection->rollBack();
            }
            throw $exception;
        }
    }
}
