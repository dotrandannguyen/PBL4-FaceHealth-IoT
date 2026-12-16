<?php
declare(strict_types=1);

final class AttendanceRuntimeDAO
{
    public function __construct(private PDO $pdo) {}

    public function acquireEmployeeLock(int $employeeId): bool
    {
        if ($this->pdo->getAttribute(PDO::ATTR_DRIVER_NAME) !== 'mysql') {
            return true;
        }

        // Legacy and work-session attendance use the same lock across midnight.
        $query = $this->pdo->prepare('SELECT GET_LOCK(:name, 5)');
        $query->execute(['name' => $this->employeeLockName($employeeId)]);
        return (int) $query->fetchColumn() === 1;
    }

    public function releaseEmployeeLock(int $employeeId): void
    {
        if ($this->pdo->getAttribute(PDO::ATTR_DRIVER_NAME) !== 'mysql') {
            return;
        }

        $query = $this->pdo->prepare('SELECT RELEASE_LOCK(:name)');
        $query->execute(['name' => $this->employeeLockName($employeeId)]);
    }

    private function employeeLockName(int $employeeId): string
    {
        return 'pbl4_att_' . $employeeId;
    }
}
