<?php
declare(strict_types=1);

require_once __DIR__ . '/AttendanceTimePolicy.php';

/** Read-only calendar-month totals for the employee and administrator attendance views. */
final class MonthlyAttendanceSummary
{
    public static function range(string $month): ?array
    {
        if (!preg_match('/\A[1-9]\d{3}-(?:0[1-9]|1[0-2])\z/', $month)) {
            return null;
        }
        $first = new DateTimeImmutable($month . '-01', new DateTimeZone('Asia/Ho_Chi_Minh'));
        return [$first->format('Y-m-d'), $first->modify('last day of this month')->format('Y-m-d')];
    }

    public static function workDate(array $row): string
    {
        return substr((string)($row['Ngay'] ?? $row['GioVao'] ?? $row['GioRa'] ?? ''), 0, 10);
    }

    public static function inRange(array $row, string $fromDate, string $toDate): bool
    {
        $date = self::workDate($row);
        return $date !== '' && $date >= $fromDate && $date <= $toDate;
    }

    public static function applicationExclusions(string $fromDate, string $toDate, ?int $employeeId = null): array
    {
        require_once __DIR__ . '/../Model/Database/Database.php';
        return self::loadExclusions(Database::getConnection(), $fromDate, $toDate, $employeeId);
    }

    public static function loadExclusions(PDO $db, string $fromDate, string $toDate, ?int $employeeId = null): array
    {
        $file = __DIR__ . '/LeaveManagementService.php';
        if (!is_file($file)) {
            return ['holidays' => [], 'leave' => []];
        }
        require_once $file;
        return LeaveManagementService::exclusions($db, $fromDate, $toDate, $employeeId);
    }

    public static function forEmployee(array $exclusions, int $employeeId): array
    {
        return [
            'holidays' => $exclusions['holidays'] ?? [],
            'leave' => $exclusions['leave'][$employeeId] ?? [],
        ];
    }

    /** Keep real punches; a holiday does not cancel deliberately scheduled overtime. */
    public static function noPunchStatus(array $row, array $exclusions, ?DateTimeImmutable $asOf = null): ?string
    {
        if (!empty($row['GioVao']) || !empty($row['GioRa'])) {
            return null;
        }
        $date = self::workDate($row);
        $holiday = isset($exclusions['holidays'][$date]);
        $overtimeShift = ($row['LoaiCa'] ?? null) === 'TANG_CA';
        foreach (($row['Timeline'] ?? []) as $segment) {
            $overtimeShift = $overtimeShift || ($segment['type'] ?? null) === 'TANG_CA';
        }
        if ($holiday && !$overtimeShift) {
            return 'Nghỉ chung';
        }
        if (!empty($exclusions['leave'][$date])) {
            return 'Nghỉ phép';
        }
        $scheduledEnd = $row['DuKienRa'] ?? null;
        $zone = new DateTimeZone('Asia/Ho_Chi_Minh');
        if (is_string($scheduledEnd) && $scheduledEnd !== ''
            && new DateTimeImmutable($scheduledEnd, $zone) <= ($asOf ?? new DateTimeImmutable('now', $zone))) {
            return 'Vắng ca';
        }
        return null;
    }

    /** Closed pairs count toward work; holidays and approved leave are unique dates. */
    public static function build(array $rows, string $fromDate, string $toDate, ?DateTimeImmutable $asOf = null, array $exclusions = []): array
    {
        $zone = new DateTimeZone('Asia/Ho_Chi_Minh');
        $clock = $asOf ?? new DateTimeImmutable('now', $zone);
        $days = [];
        $workedOrRequiredDates = [];
        $summary = ['work_days'=>0, 'regular_seconds'=>0, 'overtime_seconds'=>0, 'late'=>0, 'early'=>0, 'missing'=>0, 'absent'=>0, 'holidays'=>0, 'leave_days'=>0];
        $overtimeUnavailable = false;
        foreach ($rows as $row) {
            if (!self::inRange($row, $fromDate, $toDate)) {
                continue;
            }
            $date = self::workDate($row);
            $in = !empty($row['GioVao']) ? (string)$row['GioVao'] : null;
            $out = !empty($row['GioRa']) ? (string)$row['GioRa'] : null;
            if ($in !== null || $out !== null) {
                $workedOrRequiredDates[$date] = true;
            }
            $ledger = isset($row['RegularSeconds'], $row['OvertimeSeconds']);
            $noPunchStatus = self::noPunchStatus($row, $exclusions, $clock);
            if ($noPunchStatus === 'Nghỉ chung' || $noPunchStatus === 'Nghỉ phép') {
                continue;
            }
            // A past no-punch overtime shift on a holiday remains a required shift.
            if ($noPunchStatus === 'Vắng ca' && isset($exclusions['holidays'][$date])) {
                $workedOrRequiredDates[$date] = true;
            }
            $statuses = $row['Statuses'] ?? [];
            if (!$ledger && $statuses === []) {
                $statuses = AttendanceTimePolicy::classify($row['GioBatDau'] ?? null, $row['GioKetThuc'] ?? null, $in, $out,
                    (int)(getenv('ATTENDANCE_EARLY_CHECKIN_MINUTES') ?: 15),
                    (int)(getenv('ATTENDANCE_LATEST_CHECKIN_MINUTES_AFTER_START') ?: 720));
            }
            $entry = (string)($row['TrangThaiVao'] ?? $statuses['entry'] ?? '');
            $exit = (string)($row['TrangThaiRa'] ?? $statuses['exit'] ?? '');
            $summary['late'] += (int)str_starts_with($entry, 'Đi trễ');
            $summary['early'] += (int)str_starts_with($exit, 'Về sớm');
            // A shift with no punches is either upcoming, excused, or absent;
            // it is never also an incomplete punch pair.
            $missing = ($in !== null || $out !== null)
                && (str_starts_with($entry, 'Thiếu chấm') || str_starts_with($exit, 'Thiếu chấm'));
            // Older records do not store a missing-checkout status; only count when the
            // scheduled end (including overnight shifts) is known and has passed.
            if (!$ledger && $in !== null && $out === null && !empty($row['GioBatDau']) && !empty($row['GioKetThuc'])) {
                $start = new DateTimeImmutable($date . ' ' . $row['GioBatDau'], $zone);
                $end = new DateTimeImmutable($date . ' ' . $row['GioKetThuc'], $zone);
                if ($end <= $start) {
                    $end = $end->modify('+1 day');
                    if (substr($in, 11, 8) < $start->format('H:i:s') && substr($in, 11, 8) < substr((string)$row['GioKetThuc'], 0, 8)) {
                        $end = $end->modify('-1 day');
                    }
                }
                $missing = $end <= $clock;
            }
            $summary['missing'] += (int)$missing;
            $summary['absent'] += (int)($noPunchStatus === 'Vắng ca');
            $overtimeUnavailable = $overtimeUnavailable || !$ledger;
            if ($in === null || $out === null) {
                continue;
            }
            $elapsed = (new DateTimeImmutable($out, $zone))->getTimestamp() - (new DateTimeImmutable($in, $zone))->getTimestamp();
            if ($elapsed <= 0) {
                continue;
            }
            $days[$date] = true;
            $summary['regular_seconds'] += $ledger ? max(0, (int)$row['RegularSeconds']) : $elapsed;
            $summary['overtime_seconds'] += $ledger ? max(0, (int)$row['OvertimeSeconds']) : 0;
        }
        foreach (($exclusions['holidays'] ?? []) as $date => $name) {
            if ($date >= $fromDate && $date <= $toDate && !isset($workedOrRequiredDates[$date])) {
                $summary['holidays']++;
            }
        }
        foreach (($exclusions['leave'] ?? []) as $date => $approved) {
            if ($approved && $date >= $fromDate && $date <= $toDate
                && !isset($workedOrRequiredDates[$date]) && !isset($exclusions['holidays'][$date])) {
                $summary['leave_days']++;
            }
        }
        $summary['work_days'] = count($days);
        $summary['worked_seconds'] = $summary['regular_seconds'] + $summary['overtime_seconds'];
        if ($overtimeUnavailable) {
            $summary['overtime_seconds'] = null;
        }
        return $summary;
    }

    public static function formatDuration(?int $seconds): string
    {
        if ($seconds === null) {
            return 'Chưa có dữ liệu';
        }
        $minutes = intdiv(max(0, $seconds), 60);
        return sprintf('%d giờ %02d phút', intdiv($minutes, 60), $minutes % 60);
    }
}
