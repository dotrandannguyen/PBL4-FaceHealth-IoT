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

    /** Closed, valid pairs count toward work days and hours; exceptions are counted per shift. */
    public static function build(array $rows, string $fromDate, string $toDate, ?DateTimeImmutable $asOf = null): array
    {
        $zone = new DateTimeZone('Asia/Ho_Chi_Minh');
        $clock = $asOf ?? new DateTimeImmutable('now', $zone);
        $days = [];
        $summary = ['work_days'=>0, 'regular_seconds'=>0, 'overtime_seconds'=>0, 'late'=>0, 'early'=>0, 'missing'=>0, 'absent'=>0];
        $overtimeUnavailable = false;
        foreach ($rows as $row) {
            if (!self::inRange($row, $fromDate, $toDate)) {
                continue;
            }
            $date = self::workDate($row);
            $in = !empty($row['GioVao']) ? (string)$row['GioVao'] : null;
            $out = !empty($row['GioRa']) ? (string)$row['GioRa'] : null;
            $ledger = isset($row['RegularSeconds'], $row['OvertimeSeconds']);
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
            $missing = str_starts_with($entry, 'Thiếu chấm') || str_starts_with($exit, 'Thiếu chấm');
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
            $scheduledEnd = $row['DuKienRa'] ?? null;
            if ($in === null && $out === null && is_string($scheduledEnd) && $scheduledEnd !== ''
                && new DateTimeImmutable($scheduledEnd, $zone) <= $clock) {
                $summary['absent']++;
            }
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
