<?php
declare(strict_types=1);

/** Pure scheduling/session math; no database, camera, or application side effects. */
final class WorkSessionPlanner
{
    public const MERGE_GAP_MINUTES = 30;

    public static function intervals(array $assignments): array
    {
        $rows = [];
        foreach ($assignments as $a) {
            $date = (string)($a['NgayLamViec'] ?? $a['work_date'] ?? '');
            $start = (string)($a['GioBatDau'] ?? $a['start_time'] ?? '');
            $end = (string)($a['GioKetThuc'] ?? $a['end_time'] ?? '');
            $startAt = DateTimeImmutable::createFromFormat('!Y-m-d H:i:s', $date.' '.self::time($start), new DateTimeZone('Asia/Ho_Chi_Minh'));
            if (!$startAt) { throw new InvalidArgumentException('Invalid work assignment start.'); }
            $endAt = DateTimeImmutable::createFromFormat('!Y-m-d H:i:s', $date.' '.self::time($end), new DateTimeZone('Asia/Ho_Chi_Minh'));
            if (!$endAt) { throw new InvalidArgumentException('Invalid work assignment end.'); }
            if ($endAt == $startAt) { throw new InvalidArgumentException('Shift start and end cannot be equal.'); }
            if ($endAt < $startAt) { $endAt = $endAt->modify('+1 day'); }
            if ($endAt->getTimestamp() - $startAt->getTimestamp() > 86400) { throw new InvalidArgumentException('Shift duration exceeds 24 hours.'); }
            $kind = strtoupper((string)($a['LoaiCa'] ?? $a['shift_type'] ?? 'THUONG'));
            if (!in_array($kind, ['THUONG', 'TANG_CA'], true)) { throw new InvalidArgumentException('Invalid shift type.'); }
            $rows[] = [
                'assignment_id'=>(int)($a['MaPhanCa'] ?? $a['assignment_id'] ?? 0),
                'shift_id'=>(int)($a['MaCa'] ?? $a['shift_id'] ?? 0),
                'employee_id'=>(int)($a['MaNV'] ?? $a['employee_id'] ?? 0),
                'employee_name'=>(string)($a['HoTen'] ?? $a['employee_name'] ?? ''),
                'shift_name'=>(string)($a['TenCa'] ?? $a['shift_name'] ?? ''),
                'MaNV'=>(int)($a['MaNV'] ?? $a['employee_id'] ?? 0),
                'HoTen'=>(string)($a['HoTen'] ?? $a['employee_name'] ?? ''),
                'TenCa'=>(string)($a['TenCa'] ?? $a['shift_name'] ?? ''),
                'NgayLamViec'=>$date,'GioBatDau'=>$start,'GioKetThuc'=>$end,
                'start'=>$startAt, 'end'=>$endAt, 'type'=>$kind,
            ];
        }
        usort($rows, static fn($a,$b) => [$a['start']->getTimestamp(),$a['end']->getTimestamp()] <=> [$b['start']->getTimestamp(),$b['end']->getTimestamp()]);
        for ($i=1; $i<count($rows); $i++) {
            if ($rows[$i]['start'] < $rows[$i-1]['end']) { throw new DomainException('Assigned shifts overlap.'); }
        }
        return $rows;
    }

    public static function sessions(array $assignments, int $maxGapMinutes = self::MERGE_GAP_MINUTES): array
    {
        if ($maxGapMinutes < 0 || $maxGapMinutes > 1440) { throw new InvalidArgumentException('Invalid merge gap.'); }
        $intervals = self::intervals($assignments); $sessions=[];
        foreach ($intervals as $i) {
            $last = count($sessions)-1;
            if ($last >= 0 && $i['start']->getTimestamp()-$sessions[$last]['end']->getTimestamp() <= $maxGapMinutes*60) {
                if($i['end']->getTimestamp()>$sessions[$last]['end']->getTimestamp())$sessions[$last]['end']=$i['end'];
                $sessions[$last]['assignments'][] = $i;
            } else { $sessions[]=['start'=>$i['start'],'end'=>$i['end'],'assignments'=>[$i]]; }
        }
        return $sessions;
    }

    /** Allocate elapsed attendance only where it intersects scheduled shifts. */
    public static function allocate(array $attendanceSegments, array $assignments): array
    {
        $shifts=self::intervals($assignments); $totals=['regular_seconds'=>0,'overtime_seconds'=>0,'scheduled_overlap_seconds'=>0];
        $worked=[];
        foreach ($attendanceSegments as $segment) {
            $from=self::instant($segment['start'] ?? $segment['GioVao'] ?? null); $to=self::instant($segment['end'] ?? $segment['GioRa'] ?? null);
            if ($from && $to && $to > $from) $worked[]=['start'=>$from,'end'=>$to];
        }
        usort($worked, static fn($a,$b) => $a['start']->getTimestamp() <=> $b['start']->getTimestamp());
        $normalized=[];
        foreach ($worked as $segment) {
            $last=count($normalized)-1;
            if ($last>=0 && $segment['start'] <= $normalized[$last]['end']) {
                if ($segment['end'] > $normalized[$last]['end']) $normalized[$last]['end']=$segment['end'];
            } else $normalized[]=$segment;
        }
        foreach ($normalized as $segment) {
            $from=$segment['start']->getTimestamp(); $to=$segment['end']->getTimestamp();
            foreach ($shifts as $s) {
                $seconds=max(0,min($to,$s['end']->getTimestamp())-max($from,$s['start']->getTimestamp()));
                if ($seconds) { $key=$s['type']==='TANG_CA'?'overtime_seconds':'regular_seconds'; $totals[$key]+=$seconds; $totals['scheduled_overlap_seconds']+=$seconds; }
            }
        }
        return $totals;
    }

    public static function classify(?DateTimeImmutable $actualIn, ?DateTimeImmutable $actualOut, array $session, ?DateTimeImmutable $asOf=null): array
    {
        $asOf ??= new DateTimeImmutable('now',new DateTimeZone('Asia/Ho_Chi_Minh'));
        $first=$session['assignments'][0] ?? null; $last=$session['assignments'][count($session['assignments']??[])-1] ?? null;
        if (!$first || !$last) { throw new InvalidArgumentException('Session has no assigned shifts.'); }
        return [
            'late_minutes'=>$actualIn ? max(0,(int)floor(($actualIn->getTimestamp()-$first['start']->getTimestamp())/60)) : null,
            'missing_checkin'=>$actualIn===null && $asOf >= $first['start'],
            'early_leave_minutes'=>$actualOut ? max(0,(int)floor(($last['end']->getTimestamp()-$actualOut->getTimestamp())/60)) : null,
            'missing_checkout'=>$actualIn!==null && $actualOut===null && $asOf >= $last['end'],
        ];
    }

    private static function time(string $value): string { return preg_match('/^\d{2}:\d{2}$/',$value) ? $value.':00' : $value; }
    private static function instant(mixed $value): ?DateTimeImmutable { if ($value instanceof DateTimeImmutable) return $value; if (!is_string($value)||$value==='') return null; return new DateTimeImmutable($value,new DateTimeZone('Asia/Ho_Chi_Minh')); }
}
