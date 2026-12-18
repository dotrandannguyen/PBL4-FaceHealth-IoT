<?php
declare(strict_types=1);
require_once __DIR__.'/../Service/LeaveManagementService.php';
require_once __DIR__.'/../Service/WorkSessionAttendanceService.php';
require_once __DIR__.'/../Model/DAO/ShiftDAO.php';
require_once __DIR__.'/../Model/BO/EmployeeBO.php';
require_once __DIR__.'/../Model/BO/AccountBO.php';

$name=$argv[1]??'';
if (PHP_SAPI!=='cli' || !preg_match('/^pbl4_leave_qa_(?:clean|upgrade)_1216$/D',$name)) {
    fwrite(STDERR,"Run only against the named disposable leave QA schemas.\n");
    exit(2);
}
$db=new PDO('mysql:host=127.0.0.1;port=3306;dbname='.$name.';charset=utf8mb4','root','',[
    PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION,PDO::ATTR_DEFAULT_FETCH_MODE=>PDO::FETCH_ASSOC,PDO::ATTR_EMULATE_PREPARES=>false,
]);
if ($db->query('SELECT DATABASE()')->fetchColumn()!==$name) throw new RuntimeException('DB guard');
$db->exec("SET time_zone='+07:00'");
function requireTrue(bool $value,string $msg):void { if (!$value) throw new RuntimeException($msg); }
function refused(callable $op,string $what):void { try { $op(); } catch (DomainException|InvalidArgumentException) { return; } throw new RuntimeException('Expected refusal: '.$what); }
function single(PDO $db,string $sql,array $params=[]):mixed { $q=$db->prepare($sql);$q->execute($params);return $q->fetchColumn(); }
requireTrue(LeaveManagementService::available($db),'migration readiness');
requireTrue((int)single($db,'SELECT COUNT(*) FROM nhanvien')===0,'use a fresh disposable QA schema');

$db->exec("INSERT INTO vaitro (MaVaiTro,TenVaiTro) VALUES (901,'Nhân viên')");
$db->exec("INSERT INTO nhanvien (MaNV,HoTen,MaVaiTro,DaXoa) VALUES (901,'QA An',901,0),(902,'QA Bình',901,0)");
$db->exec("INSERT INTO calamviec (MaCa,TenCa,GioBatDau,GioKetThuc,LoaiCa,TrangThai) VALUES
  (901,'QA sáng','08:00','12:00','THUONG',1),(902,'QA chiều','13:00','17:00','THUONG',1),
  (903,'QA qua đêm','22:00','06:00','THUONG',1),(904,'QA làm ngày nghỉ','13:00','17:00','TANG_CA',1)");
$db->exec("INSERT INTO phancanhanvien (MaPhanCa,MaNV,MaCa,NgayLamViec) VALUES
   (901,901,901,'2026-12-10'),(902,901,902,'2026-12-10'),(903,901,903,'2026-12-11'),
   (904,901,901,'2026-12-14'),(905,901,901,'2026-12-15'),(906,901,902,'2026-12-17'),(907,902,901,'2026-12-14')");
$tz=new DateTimeZone('Asia/Ho_Chi_Minh');
$clock=static fn()=>new DateTimeImmutable('2026-12-16 18:15:00',$tz);
$svc=new LeaveManagementService($db,$clock);
refused(fn()=>$svc->act('employee',901,110,['action'=>'quota_calculate']),'employee cannot issue quota');
$seedPolicy = AnnualLeavePolicy::calculateForCutoff('2020-01-01', '2026-06-30');
(new LeaveManagementDAO($db))->savePolicy(901,2026,json_encode($seedPolicy,JSON_THROW_ON_ERROR),111,'2026-06-30 00:00:00');
$s=$svc->state('employee',901,2026);
requireTrue(array_keys($s['employees'])===[901] && $svc->balance($s,901,2026)['quota_twelfths']===144,'own scope and fixed 12-day policy');
requireTrue(in_array(901,array_column($s['correctionOptions'],'id'),true) && in_array(902,array_column($s['correctionOptions'],'id'),true),'two independent shift options');
$svc->act('admin',0,111,['action'=>'holiday_save','date'=>'2026-12-14','name'=>'Ngày nghỉ QA']);
$svc->act('employee',901,110,['action'=>'request_send','type'=>'leave','from'=>'2026-12-14','to'=>'2026-12-15','reason'=>'Việc riêng QA']);
$id=(int)single($db,'SELECT MAX(MaYeuCau) FROM yeucaunhanvien');
$s=$svc->state('employee',901,2026);
requireTrue($s['requests'][0]['days']===['2026-12-15'] && $svc->balance($s,901,2026)['remaining']===12,'holiday not charged, pending not charged');
refused(fn()=>$svc->act('employee',902,112,['action'=>'request_cancel','id'=>$id]),'employee cannot cancel someone else');
$svc->act('admin',0,111,['action'=>'decide','id'=>$id,'decision'=>'approved']);
requireTrue($svc->balance($svc->state('employee',901,2026),901,2026)['remaining']===11,'approved day charged exactly once');
refused(fn()=>$svc->act('admin',0,111,['action'=>'decide','id'=>$id,'decision'=>'approved']),'duplicate approval');
refused(fn()=>$svc->act('admin',0,111,['action'=>'holiday_delete','date'=>'2026-12-14']),'no retroactive unholiday in paid request');
$m=LeaveManagementService::exclusions($db,'2026-12-01','2026-12-31',901);
requireTrue(isset($m['holidays']['2026-12-14'],$m['leave'][901]['2026-12-15']),'read exclusion mapping');
$shift=new ShiftDAO($db);
$employeeBO=new EmployeeBO($db);
$accountBO=new AccountBO($db);
$fixturePassword='fixture-2026-only';
$hash=password_hash($fixturePassword,PASSWORD_DEFAULT);
$newEmployee=$employeeBO->createEmployeeWithAccount('QA nhân viên mới','qa.new.employee',$hash);
$account=$accountBO->authenticate('qa.new.employee',$fixturePassword);
requireTrue($account!==null && ($account['is_admin']??true)===false && (int)$account['ma_nv']===$newEmployee,'created employee can sign in with correct employee role');
requireTrue($accountBO->authenticate('qa.new.employee','wrong-fixture')===null,'incorrect password refused');
refused(fn()=>$employeeBO->createEmployeeWithAccount('QA duplicate','qa.new.employee',$hash),'duplicate username rejected');
requireTrue((int)single($db,"SELECT COUNT(*) FROM nhanvien WHERE HoTen='QA duplicate'")===0,'duplicate account leaves no orphan employee');
$shift->saveAssignment($newEmployee,901,'2026-12-16');
$shift->saveAssignment($newEmployee,901,'2026-12-16');
requireTrue((int)single($db,'SELECT COUNT(*) FROM phancanhanvien WHERE MaNV=? AND NgayLamViec=?',[$newEmployee,'2026-12-16'])===1,'new employee assignment idempotency');

refused(fn()=>$shift->saveAssignment(901,902,'2026-12-15'),'new shift on approved leave refused');
refused(fn()=>$shift->saveAssignment(901,902,'2026-12-14'),'normal new shift on holiday refused');
$shift->saveAssignment(902,904,'2026-12-14');
requireTrue((int)single($db,'SELECT COUNT(*) FROM phancanhanvien WHERE MaNV=902 AND MaCa=904')===1,'explicit holiday overtime kept');

foreach ([904,905,906,907] as $bad) {
    refused(fn()=>$svc->act('employee',901,110,['action'=>'request_send','type'=>'correction','shift_id'=>$bad,'time_in'=>'08:00','time_out'=>'12:00','reason'=>'QA invalid']),"invalid shift $bad");
}
$svc->act('employee',901,110,['action'=>'request_send','type'=>'correction','shift_id'=>903,'time_in'=>'22:02','time_out'=>'06:03','reason'=>'QA thiếu hai lượt ca đêm']);
$correction=(int)single($db,'SELECT MAX(MaYeuCau) FROM yeucaunhanvien');
$svc->act('admin',0,111,['action'=>'decide','id'=>$correction,'decision'=>'approved','note'=>'Đối chiếu QA']);
$row=$db->query("SELECT GioVao,GioRa,BoSungVao,BoSungRa,AnhVao,AnhRa FROM phienchamcong WHERE MaNV=901 AND DuKienVao='2026-12-11 22:00:00'")->fetch();
requireTrue($row && $row['GioVao']==='2026-12-11 22:02:00' && $row['GioRa']==='2026-12-12 06:03:00','overnight approval writes both missing fields atomically');
requireTrue($row['AnhVao']===null && $row['AnhRa']===null && (int)json_decode($row['BoSungRa'],true)['actor_id']===111,'manual audit, no fabricated evidence');
requireTrue((int)single($db,'SELECT XuLyBoi FROM yeucaunhanvien WHERE MaYeuCau=?',[$correction])===111,'decision actor persisted');
requireTrue(count($svc->state('employee',902,2026)['requests'])===0,'requests cannot leak to another employee');
$attendance=new WorkSessionAttendanceService($db,$tz,15,45,false,5,static fn()=>new DateTimeImmutable('2026-12-15 08:02:00',$tz));
$kiosk=$attendance->process(901,1,null,'CHECK_IN');
requireTrue(($kiosk['status']??null)==='error' && str_contains($kiosk['message'],'nghỉ phép'),'automatic check-in blocked on paid leave');
echo "PASS: MariaDB employee/account creation and login, unique shift, annual quota, holiday policy, role/ownership, approved leave, shift scheduling, overnight correction, audit, kiosk lock.\n";
