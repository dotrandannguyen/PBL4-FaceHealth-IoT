<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/HealthDAO.php';
require_once __DIR__ . '/../HealthModel.php';
final class HealthBO extends DataBO
{
    protected static function daoClass(): string { return HealthDAO::class; }

    /** Inclusive calendar-day presets in Vietnamese local time. */
    public static function recentRange(int $days, ?DateTimeImmutable $now = null): array
    {
        if (!in_array($days, [10, 20], true)) {
            throw new InvalidArgumentException('Khoảng thống kê không hợp lệ.');
        }
        $timezone = new DateTimeZone('Asia/Ho_Chi_Minh');
        $today = ($now ?? new DateTimeImmutable('now', $timezone))->setTimezone($timezone)->setTime(0, 0);
        return [$today->modify('-' . ($days - 1) . ' days')->format('Y-m-d'), $today->format('Y-m-d')];
    }

    /** A rate is undefined until there is at least one valid AI classification. */
    public function statusStatistics(int $employeeId, string $fromDate, string $toDate): array
    {
        if ($employeeId < 1) {
            throw new InvalidArgumentException('Mã nhân viên không hợp lệ.');
        }
        $row = $this->dao->findStatusStatistics($employeeId, $fromDate, $toDate);
        return self::summarizeStatusRow($row);
    }

    public function adminStatusStatistics(array $filters): array
    {
        return array_map(static fn(array $row): array => [
            'MaNV' => (int)$row['MaNV'],
            'HoTen' => $row['HoTen'],
        ] + self::summarizeStatusRow($row), $this->dao->findAdminStatusStatistics($filters));
    }

    private static function summarizeStatusRow(array $row): array
    {
        $normal = (int)($row['NormalCount'] ?? 0);
        $fatigue = (int)($row['FatigueCount'] ?? 0);
        $total = $normal + $fatigue;
        return [
            'NormalCount' => $normal,
            'FatigueCount' => $fatigue,
            'RecordedDays' => (int)($row['RecordedDays'] ?? 0),
            'TotalCount' => $total,
            'NormalPercent' => $total === 0 ? null : round(100 * $normal / $total, 1),
            'FatiguePercent' => $total === 0 ? null : round(100 * $fatigue / $total, 1),
        ];
    }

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

