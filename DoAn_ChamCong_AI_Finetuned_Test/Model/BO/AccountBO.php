<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/AccountDAO.php';
require_once __DIR__ . '/../AccountModel.php';
require_once __DIR__ . '/../Bean/Account.php';
final class AccountBO extends DataBO
{
    protected static function daoClass(): string { return AccountDAO::class; }

    public function authenticate(string $username, string $password): ?array
    {
        $username = trim($username);
        if ($username === '' || $password === '' || strlen($username) > 100) {
            return null;
        }
        $row = $this->dao->authenticate($username, $password);
        return $row === null ? null : Account::fromRow($row)->toArray();
    }

    public function findForEmployee(int $employeeId): ?array
    {
        if ($employeeId < 1) {
            throw new InvalidArgumentException('Mã nhân viên phải là số nguyên dương.');
        }
        $row = $this->dao->findForEmployee($employeeId);
        return $row === null ? null : Account::fromRow($row)->toArray();
    }
}
