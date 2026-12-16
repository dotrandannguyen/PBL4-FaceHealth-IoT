<?php
declare(strict_types=1);

require_once __DIR__ . '/LeaveManagementService.php';

final class LeaveSchedulePolicy
{
    public static function blockingReason(array $exclusions, int $employee, string $date, string $shiftType): ?string
    {
        if (isset($exclusions['leave'][$employee][$date])) {
            return 'Nhân viên đã được duyệt nghỉ phép ngày ' . $date . '.';
        }
        if (isset($exclusions['holidays'][$date]) && strtoupper($shiftType) !== 'TANG_CA') {
            return 'Ngày ' . $date . ' là ngày nghỉ chung. Chỉ phân ca tăng ca nếu có làm ngày nghỉ.';
        }
        return null;
    }

    public static function forDay(PDO $db, int $employee, string $date, string $shiftType): ?string
    {
        return self::blockingReason(LeaveManagementService::exclusions($db, $date, $date, $employee), $employee, $date, $shiftType);
    }

    public static function forPlan(array $exclusions, int $employee, array $plan): ?string
    {
        foreach ($plan['assignments'] as $assignment) {
            $message = self::blockingReason($exclusions, $employee, (string)$assignment['NgayLamViec'], (string)$assignment['type']);
            if ($message !== null) {
                return $message;
            }
        }
        return null;
    }
}
