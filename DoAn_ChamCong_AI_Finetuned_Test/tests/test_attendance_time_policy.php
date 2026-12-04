<?php
declare(strict_types=1);
require_once dirname(__DIR__) . '/Service/AttendanceTimePolicy.php';
$tz = new DateTimeZone('Asia/Ho_Chi_Minh');
$shiftStart = new DateTimeImmutable('2026-12-03 08:00:00', $tz);
$shiftEnd = new DateTimeImmutable('2026-12-03 17:00:00', $tz);
$cases = [
    ['00:08:30', false, 'TOO_EARLY'],
    ['07:44:00', false, 'TOO_EARLY'],
    ['07:45:00', true, null],
    ['08:00:00', true, null],
    ['08:10:00', true, null],
    ['10:00:00', true, null],
    ['10:00:01', true, null],
    ['16:30:00', true, null],
    ['17:00:00', false, 'SHIFT_ENDED'],
    ['23:59:00', false, 'SHIFT_ENDED'],
];
$failed = 0;
foreach ($cases as [$time, $expectedAllowed, $expectedReason]) {
    $now = new DateTimeImmutable('2026-12-03 ' . $time, $tz);
    $actual = AttendanceTimePolicy::checkinWindow($now, $shiftStart, $shiftEnd, 15, 720);
    $ok = $actual['allowed'] === $expectedAllowed && $actual['reason'] === $expectedReason;
    echo ($ok ? 'PASS' : 'FAIL') . " - regular shift {$time}\n";
    if (!$ok) $failed++;
}
$configuredCutoff = AttendanceTimePolicy::checkinWindow(new DateTimeImmutable('2026-12-03 10:00:01', $tz), $shiftStart, $shiftEnd, 15, 120);
$ok = !$configuredCutoff['allowed'] && $configuredCutoff['reason'] === 'TOO_LATE';
echo ($ok ? 'PASS' : 'FAIL') . " - configurable latest check-in bound\n";
if (!$ok) $failed++;
$nightStart = new DateTimeImmutable('2026-12-03 22:00:00', $tz);
$nightEnd = new DateTimeImmutable('2026-12-04 06:00:00', $tz);
foreach ([['21:44:00', false], ['21:45:00', true], ['22:00:00', true], ['23:59:00', true]] as [$time, $expected]) {
    $now = new DateTimeImmutable('2026-12-03 ' . $time, $tz);
    $actual = AttendanceTimePolicy::checkinWindow($now, $nightStart, $nightEnd, 15, 120);
    $ok = $actual['allowed'] === $expected;
    echo ($ok ? 'PASS' : 'FAIL') . " - overnight shift {$time}\n";
    if (!$ok) $failed++;
}
$nextDaySix = new DateTimeImmutable('2026-12-04 06:00:00', $tz);
$nextDayResult = AttendanceTimePolicy::checkinWindow($nextDaySix, $nightStart, $nightEnd, 15, 120);
$ok = !$nextDayResult['allowed'] && $nextDayResult['reason'] === 'SHIFT_ENDED';
echo ($ok ? 'PASS' : 'FAIL') . " - overnight shift ends at 06:00\n";
if (!$ok) $failed++;
$anomalous = AttendanceTimePolicy::isAnomalouslyEarly(new DateTimeImmutable('2026-12-03 00:08:30', $tz), $shiftStart, 15);
$normalEarly = AttendanceTimePolicy::isAnomalouslyEarly(new DateTimeImmutable('2026-12-03 07:45:00', $tz), $shiftStart, 15);
foreach ([[$anomalous, true, '00:08 is anomalous'], [$normalEarly, false, '07:45 is valid early check-in']] as [$actual, $expected, $label]) {
    $ok = $actual === $expected;
    echo ($ok ? 'PASS' : 'FAIL') . " - {$label}\n";
    if (!$ok) $failed++;
}
$classified = [
    ['00:08:30', null, 'Bất thường', 'Đang làm việc'],
    ['07:45:00', null, 'Đúng giờ', 'Đang làm việc'],
    ['08:10:00', null, 'Đi trễ (10 phút)', 'Đang làm việc'],
    ['08:00:00', '16:30:00', 'Đúng giờ', 'Về sớm (30 phút)'],
    ['08:00:00', '17:00:00', 'Đúng giờ', 'Đúng giờ'],
];
foreach ($classified as [$entry, $exit, $expectedEntry, $expectedExit]) {
    $result = AttendanceTimePolicy::classify('08:00:00', '17:00:00', '2026-12-03 ' . $entry, $exit === null ? null : '2026-12-03 ' . $exit);
    $ok = $result['entry'] === $expectedEntry && $result['exit'] === $expectedExit;
    echo ($ok ? 'PASS' : 'FAIL') . " - classification {$entry}" . ($exit === null ? '' : "/{$exit}") . "\n";
    if (!$ok) $failed++;
}
$overnightClassification = AttendanceTimePolicy::classify('22:00:00', '06:00:00', '2026-12-03 22:00:00', '2026-12-04 05:00:00');
$ok = $overnightClassification['entry'] === 'Đúng giờ' && $overnightClassification['exit'] === 'Về sớm (60 phút)';
echo ($ok ? 'PASS' : 'FAIL') . " - overnight checkout status uses next calendar day\n";
if (!$ok) $failed++;
$overnightLateCheckin = AttendanceTimePolicy::classify('22:00:00', '06:00:00', '2026-12-04 00:08:00', '2026-12-04 05:00:00');
$ok = $overnightLateCheckin['entry'] === 'Đi trễ (128 phút)' && $overnightLateCheckin['exit'] === 'Về sớm (60 phút)';
echo ($ok ? 'PASS' : 'FAIL') . " - post-midnight check-in is attached to prior overnight shift\n";
if (!$ok) $failed++;
exit($failed === 0 ? 0 : 1);
