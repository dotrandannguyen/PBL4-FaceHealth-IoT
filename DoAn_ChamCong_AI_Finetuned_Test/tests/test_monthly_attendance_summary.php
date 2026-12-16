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
ensure($sum['late']===1 && $sum['early']===1 && $sum['missing']===1,'Separate shift exceptions');
$legacy=MonthlyAttendanceSummary::build([['GioVao'=>'2028-02-10 08:00:00','GioRa'=>'2028-02-10 10:00:00']],$start,$end);
ensure($legacy['work_days']===1 && $legacy['worked_seconds']===7200 && $legacy['overtime_seconds']===null,'Legacy hours without invented overtime');
ensure(MonthlyAttendanceSummary::build([],$start,$end)['work_days']===0,'Empty month');
$noPunch=[['Ngay'=>'2028-02-21','GioVao'=>null,'GioRa'=>null,'DuKienRa'=>'2028-02-21 17:00:00','RegularSeconds'=>0,'OvertimeSeconds'=>0]];
$noPunch[]=['Ngay'=>'2028-02-22','GioVao'=>null,'GioRa'=>null,'DuKienRa'=>'2028-02-23 06:00:00','RegularSeconds'=>0,'OvertimeSeconds'=>0];
$noPunch[]=['Ngay'=>'2028-02-21','GioVao'=>'2028-02-21 08:00:00','GioRa'=>null,'DuKienRa'=>'2028-02-21 17:00:00','RegularSeconds'=>0,'OvertimeSeconds'=>0];
$now=new DateTimeImmutable('2028-02-22 23:00:00',new DateTimeZone('Asia/Ho_Chi_Minh'));
ensure(MonthlyAttendanceSummary::build($noPunch,$start,$end,$now)['absent']===1,'Only ended shifts without either punch are absences');
echo "MONTHLY_SUMMARY_TEST_OK\n";