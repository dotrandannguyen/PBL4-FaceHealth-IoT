<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/HealthDAO.php';
require_once __DIR__ . '/../HealthModel.php';
final class HealthBO extends DataBO
{
    protected static function daoClass(): string { return HealthDAO::class; }

    /** Validate an authenticated device measurement and persist it to the clone health history. */
    public function recordDeviceReading(int $employeeId, int $heartRate, float $spo2): int
    {
        if ($employeeId < 1) {
            throw new InvalidArgumentException('Mã nhân viên không hợp lệ.');
        }
        if ($heartRate < 20 || $heartRate > 250) {
            throw new InvalidArgumentException('Nhịp tim phải nằm trong khoảng 20–250 bpm.');
        }
        if (!is_finite($spo2) || $spo2 < 0 || $spo2 > 100) {
            throw new InvalidArgumentException('SpO₂ phải nằm trong khoảng 0–100%.');
        }
        if (!$this->dao->employeeExists($employeeId)) {
            throw new DomainException('Nhân viên không tồn tại hoặc đã nghỉ việc.');
        }

        Database::assertFineTunedCloneConnection();
        return $this->dao->insertDeviceReading($employeeId, $heartRate, $spo2);
    }

    /** Persist AI2 fatigue classification ('Normal' => 1, 'Fatigue' => 2) into LichSuTrangThai. */
    public function recordFatigueStatus(int $employeeId, string $label): ?int
    {
        if ($employeeId < 1) {
            return null;
        }
        $expressionId = match ($label) {
            'Normal' => 1,
            'Fatigue' => 2,
            default => null,
        };
        if ($expressionId === null) {
            return null;
        }
        Database::assertFineTunedCloneConnection();
        return $this->dao->insertFatigueStatus($employeeId, $expressionId);
    }
}

