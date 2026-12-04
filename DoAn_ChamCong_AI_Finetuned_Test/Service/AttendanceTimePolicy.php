<?php
declare(strict_types=1);

final class AttendanceTimePolicy
{
    /** Return a machine-readable rejection reason for a scheduled check-in. */
    public static function checkinWindow(DateTimeImmutable $now, DateTimeImmutable $start, DateTimeImmutable $end, int $earlyMinutes, int $latestMinutesAfterStart = 720): array
    {
        $opensAt = $start->modify('-' . max(0, min(180, $earlyMinutes)) . ' minutes');
        if ($now < $opensAt) return ['allowed' => false, 'reason' => 'TOO_EARLY', 'opens_at' => $opensAt];
        if ($now >= $end) return ['allowed' => false, 'reason' => 'SHIFT_ENDED', 'opens_at' => $opensAt];
        if ($now > $start->modify('+' . max(1, min(720, $latestMinutesAfterStart)) . ' minutes')) return ['allowed' => false, 'reason' => 'TOO_LATE', 'opens_at' => $opensAt];
        return ['allowed' => true, 'reason' => null, 'opens_at' => $opensAt];
    }

    public static function isAnomalouslyEarly(DateTimeImmutable $checkin, DateTimeImmutable $start, int $earlyMinutes): bool
    {
        return $checkin < $start->modify('-' . max(0, min(180, $earlyMinutes)) . ' minutes');
    }

    public static function classify(?string $shiftStart, ?string $shiftEnd, ?string $checkIn, ?string $checkOut, int $earlyMinutes = 15, int $latestMinutesAfterStart = 720): array
    {
        if ($checkIn === null || $checkIn === '') return ['entry' => 'Chưa chấm công', 'exit' => '--', 'overall' => 'Chưa chấm công'];
        $timezone = new DateTimeZone('Asia/Ho_Chi_Minh');
        $entryAt = new DateTimeImmutable($checkIn, $timezone);
        $startTime = $shiftStart === null ? null : substr($shiftStart, 0, 8);
        $endTime = $shiftEnd === null ? null : substr($shiftEnd, 0, 8);
        $overnight = $startTime !== null && $endTime !== null && $endTime <= $startTime;
        $shiftDate = new DateTimeImmutable($entryAt->format('Y-m-d'), $timezone);
        // A check-in after midnight belongs to the previous day's overnight shift
        // when its local clock time is still before that shift's end.
        if ($overnight && $entryAt->format('H:i:s') < $endTime) {
            $shiftDate = $shiftDate->modify('-1 day');
        }
        $startAt = $startTime === null ? null : new DateTimeImmutable($shiftDate->format('Y-m-d') . ' ' . $startTime, $timezone);
        $endAt = null;
        if ($endTime !== null && $startAt !== null) {
            $endAt = new DateTimeImmutable($shiftDate->format('Y-m-d') . ' ' . $endTime, $timezone);
            if ($endAt <= $startAt) $endAt = $endAt->modify('+1 day');
        }
        $earlyMinutes = max(0, min(180, $earlyMinutes));
        $latestMinutesAfterStart = max(1, min(720, $latestMinutesAfterStart));
        $outsideWindow = $startAt !== null && (
            $entryAt < $startAt->modify('-' . $earlyMinutes . ' minutes')
            || $entryAt > $startAt->modify('+' . $latestMinutesAfterStart . ' minutes')
            || ($endAt !== null && $entryAt >= $endAt)
        );
        $lateMinutes = $startAt !== null && $entryAt > $startAt ? (int)floor(($entryAt->getTimestamp() - $startAt->getTimestamp()) / 60) : 0;
        $entry = $outsideWindow ? 'Bất thường' : ($lateMinutes > 0 ? 'Đi trễ (' . $lateMinutes . ' phút)' : 'Đúng giờ');
        if ($checkOut === null || $checkOut === '') {
            $exit = 'Đang làm việc';
        } else {
            $exitAt = new DateTimeImmutable($checkOut, $timezone);
            $earlyLeaveMinutes = $endAt !== null && $exitAt < $endAt ? (int)floor(($endAt->getTimestamp() - $exitAt->getTimestamp()) / 60) : 0;
            $exit = $outsideWindow ? 'Bất thường' : ($earlyLeaveMinutes > 0 ? 'Về sớm (' . $earlyLeaveMinutes . ' phút)' : 'Đúng giờ');
        }
        $overall = $entry === 'Bất thường' ? 'Bất thường'
            : ($exit === 'Đang làm việc' ? $entry . ' · Đang làm việc'
                : ($entry === 'Đúng giờ' && $exit === 'Đúng giờ' ? 'Hoàn thành' : $entry . ' · ' . $exit));
        return ['entry' => $entry, 'exit' => $exit, 'overall' => $overall];
    }
}
