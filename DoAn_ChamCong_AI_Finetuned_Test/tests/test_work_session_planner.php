<?php
require_once __DIR__.'/../Service/WorkSessionPlanner.php';
function ok(bool $v,string $m):void{if(!$v)throw new RuntimeException($m);}
function a(string $date,string $s,string $e,string $type='THUONG',int $id=1):array{return ['NgayLamViec'=>$date,'GioBatDau'=>$s,'GioKetThuc'=>$e,'LoaiCa'=>$type,'MaCa'=>$id,'MaPhanCa'=>$id];}
foreach ([15=>1,30=>1,31=>2,120=>2] as $gap=>$expected) { $start=new DateTimeImmutable('2026-12-03 08:00:00'); $second=$start->modify('+'.(60+$gap).' minutes'); $rows=[a('2026-12-03','08:00','09:00'),a($second->format('Y-m-d'),$second->format('H:i'),'10:00')]; ok(count(WorkSessionPlanner::sessions($rows,30))===$expected,"gap $gap"); }
$three=[a('2026-12-03','08:00','09:00'),a('2026-12-03','09:00','10:00'),a('2026-12-03','10:20','11:00')]; ok(count(WorkSessionPlanner::sessions($three,30))===1,'three shifts merge');
$night=[a('2026-12-03','22:00','06:00'),a('2026-12-04','06:15','08:00','TANG_CA',2)]; ok(count(WorkSessionPlanner::sessions($night,30))===1,'overnight merge');
try { WorkSessionPlanner::intervals([a('2026-12-03','22:00','06:00'),a('2026-12-04','05:00','08:00')]); throw new RuntimeException('overlap not detected'); } catch(DomainException $e) { ok(str_contains($e->getMessage(),'overlap'),'overlap'); }
$alloc=WorkSessionPlanner::allocate([['start'=>'2026-12-03 08:00:00','end'=>'2026-12-03 12:00:00'],['start'=>'2026-12-03 13:00:00','end'=>'2026-12-03 17:30:00']],[a('2026-12-03','08:00','12:00'),a('2026-12-03','13:00','17:00','TANG_CA',2)]); ok($alloc['regular_seconds']===14400 && $alloc['overtime_seconds']===14400,'allocate no break and no unscheduled OT');
$dedupAlloc=WorkSessionPlanner::allocate([['start'=>'2026-12-03 08:00:00','end'=>'2026-12-03 10:00:00'],['start'=>'2026-12-03 09:00:00','end'=>'2026-12-03 11:00:00']],[a('2026-12-03','08:00','12:00')]); ok($dedupAlloc['regular_seconds']===10800,'overlapping attendance segments are not double-counted');
try {
    WorkSessionPlanner::intervals([['work_date'=>'2026-12-03','start_time'=>'08:00:00','end_time'=>'08:00:00']]);
    throw new RuntimeException('Equal start/end must be rejected');
} catch (InvalidArgumentException) { /* expected */ }

echo "PASS: gap merge, split, overnight, overlap, time allocation\n";
