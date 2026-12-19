<?php
declare(strict_types=1);
require_once __DIR__ . '/../Service/MonthlyAttendanceSummary.php';

function ensure(bool $condition, string $what): void {
    if (!$condition) throw new RuntimeException($what);
}
[$start,$end] = MonthlyAttendanceSummary::range('2028-02');
ensure($start === '2028-02-01' && $end === '2028-02-29', 'Leap-month bounds');
ensure(MonthlyAttendanceSummary::range('2028-13') === null, 'Invalid month');

function shiftRow(string $d, string $in, string $out, int $sec, int $ot): array {
    return ['Ngay'=>$d,'GioVao'=>"$d $in",'GioRa'=>"$d $out",'RegularSeconds'=>$sec,'OvertimeSeconds'=>$ot];
}
$rows=[];
for ($i=1; $i<=12; $i++) {
    $rows[]=shiftRow(sprintf('2028-02-%02d',$i),'08:00:00','09:00:00',3600,0);
}
$rows[]=shiftRow('2028-02-12','10:00:00','11:00:00',1800,1800);
$rows[]=shiftRow('2028-03-01','08:00:00','09:00:00',3600,0);
$rows[]=['Ngay'=>'2028-02-20','GioVao'=>'2028-02-20 08:30:00','GioRa'=>null,'TrangThaiVao'=>'Di tre','TrangThaiRa'=>'Thieu cham ra','RegularSeconds'=>900,'OvertimeSeconds'=>100];
$rows[array_key_last($rows)]['TrangThaiVao']="\u{0110}i tr\u{1EC5} (30 ph\u{00FA}t)";
$rows[array_key_last($rows)]['TrangThaiRa']="Thi\u{1EBF}u ch\u{1EA5}m ra";
$rows[0]['TrangThaiRa']="V\u{1EC1} s\u{1EDB}m (5 ph\u{00FA}t)";
$sum=MonthlyAttendanceSummary::build($rows,$start,$end);
ensure($sum['work_days']===12 && $sum['worked_seconds']===46800 && $sum['overtime_seconds']===1800,'All monthly rows, dedup days, omit open sessions and next month');
ensure($sum['late']===1 && !array_key_exists('early',$sum) && $sum['missing']===1,'Separate shift exceptions');
$legacy=MonthlyAttendanceSummary::build([['GioVao'=>'2028-02-10 08:00:00','GioRa'=>'2028-02-10 10:00:00']],$start,$end);
ensure($legacy['work_days']===1 && $legacy['worked_seconds']===7200 && $legacy['overtime_seconds']===null,'Legacy hours without invented overtime');
ensure(MonthlyAttendanceSummary::build([],$start,$end)['work_days']===0,'Empty month');
$noPunch=[['Ngay'=>'2028-02-21','GioVao'=>null,'GioRa'=>null,'DuKienRa'=>'2028-02-21 17:00:00','RegularSeconds'=>0,'OvertimeSeconds'=>0]];
$noPunch[]=['Ngay'=>'2028-02-22','GioVao'=>null,'GioRa'=>null,'DuKienRa'=>'2028-02-23 06:00:00','RegularSeconds'=>0,'OvertimeSeconds'=>0];
$noPunch[]=['Ngay'=>'2028-02-21','GioVao'=>'2028-02-21 08:00:00','GioRa'=>null,'DuKienRa'=>'2028-02-21 17:00:00','RegularSeconds'=>0,'OvertimeSeconds'=>0];
$now=new DateTimeImmutable('2028-02-22 23:00:00',new DateTimeZone('Asia/Ho_Chi_Minh'));
ensure(MonthlyAttendanceSummary::build($noPunch,$start,$end,$now)['absent']===1,'Only ended shifts without either punch are absences');

function scheduled(string $day, bool $overtime = false): array {
    return [
        'Ngay'=>$day, 'GioVao'=>null, 'GioRa'=>null, 'DuKienRa'=>"$day 17:00:00",
        'TrangThaiVao'=>"Thi\u{1EBF}u ch\u{1EA5}m v\u{00E0}o",
        'RegularSeconds'=>0, 'OvertimeSeconds'=>0,
        'Timeline'=>[['type'=>$overtime?'TANG_CA':'HANH_CHINH']],
    ];
}
$calendar = MonthlyAttendanceSummary::forEmployee([
    'holidays' => ['2028-01-30'=>'Previous month','2028-02-03'=>'Holiday','2028-02-05'=>'Holiday overtime','2028-02-06'=>'Worked holiday','2028-02-08'=>'Overlap','2028-03-01'=>'Next month'],
    'leave' => [17=>['2028-02-04'=>true,'2028-02-07'=>true,'2028-02-08'=>true,'2028-02-09'=>true,'2028-03-02'=>true],42=>['2028-02-10'=>true]],
], 17);
$regularHoliday = scheduled('2028-02-03');
$paidLeave = scheduled('2028-02-04');
$overtimeHoliday = scheduled('2028-02-05', true);
$workedHoliday = shiftRow('2028-02-06', '08:00:00', '12:00:00', 3600, 10800);
$workedLeave = shiftRow('2028-02-07', '08:00:00', '10:00:00', 7200, 0);
$future = scheduled('2028-02-27');
$summary = MonthlyAttendanceSummary::build([$regularHoliday,$paidLeave,$paidLeave,$overtimeHoliday,$workedHoliday,$workedLeave,scheduled('2028-02-10'),$future],$start,$end,$now,$calendar);
ensure($summary['work_days']===2 && $summary['worked_seconds']===21600 && $summary['overtime_seconds']===10800, 'Real punches preserve actual time including holiday and leave');
ensure($summary['holidays']===2 && $summary['leave_days']===2, 'Unique holidays and paid leave, holiday overlap wins; worked and out-of-month dates not counted');
ensure($summary['absent']===2 && $summary['missing']===0, 'Elapsed normal and holiday overtime shifts are absent without double-counting incomplete punches');
ensure(MonthlyAttendanceSummary::noPunchStatus($regularHoliday,$calendar,$now)==="Ngh\u{1EC9} chung", 'Holiday status');
ensure(MonthlyAttendanceSummary::noPunchStatus($paidLeave,$calendar,$now)==="Ngh\u{1EC9} ph\u{00E9}p", 'Paid leave status');
ensure(MonthlyAttendanceSummary::noPunchStatus($overtimeHoliday,$calendar,$now)==="V\u{1EAF}ng ca", 'Holiday overtime remains explicitly scheduled');
ensure(MonthlyAttendanceSummary::noPunchStatus($workedHoliday,$calendar,$now)===null, 'Expose actual punch status');
ensure(MonthlyAttendanceSummary::noPunchStatus($future,$calendar,$now)===null, 'Do not show future absence');

echo "MONTHLY_SUMMARY_TEST_OK\n";