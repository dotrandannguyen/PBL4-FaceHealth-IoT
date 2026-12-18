<?php
declare(strict_types=1);
require_once dirname(__DIR__).'/Service/ManualAttendanceService.php';

$db=new PDO('sqlite::memory:',null,null,[PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION,PDO::ATTR_DEFAULT_FETCH_MODE=>PDO::FETCH_ASSOC]);
$db->exec(<<<'SQL'
CREATE TABLE NhanVien(MaNV INTEGER PRIMARY KEY,HoTen TEXT,DaXoa INTEGER DEFAULT 0);
CREATE TABLE CaLamViec(MaCa INTEGER PRIMARY KEY,TenCa TEXT,GioBatDau TEXT,GioKetThuc TEXT,LoaiCa TEXT);
CREATE TABLE PhanCaNhanVien(MaPhanCa INTEGER PRIMARY KEY,MaNV INTEGER,MaCa INTEGER,NgayLamViec TEXT);
CREATE TABLE ChamCong(MaCC INTEGER PRIMARY KEY,MaNV INTEGER,GioVao TEXT);
CREATE TABLE PhienChamCong(MaPhien INTEGER PRIMARY KEY,MaNV INTEGER,MaTB INTEGER,DuKienVao TEXT,DuKienRa TEXT,GioVao TEXT,GioRa TEXT,AnhVao TEXT,AnhRa TEXT,TrangThai TEXT);
CREATE TABLE PhienChamCongDot(MaDot INTEGER PRIMARY KEY,MaPhien INTEGER,GioVao TEXT,GioRa TEXT,AnhVao TEXT,AnhRa TEXT);
CREATE TABLE PhienChamCongPhanCa(MaPhien INTEGER,MaPhanCa INTEGER,PRIMARY KEY(MaPhien,MaPhanCa));
CREATE TABLE CauHinhChamCong(MaCauHinh TEXT,GiaTri TEXT);
INSERT INTO NhanVien VALUES(22,'Test employee',0),(23,'Second employee',0);
INSERT INTO CaLamViec VALUES(1,'Day shift','08:00:00','17:00:00','THUONG'),(2,'Night shift','22:00:00','06:00:00','THUONG');
INSERT INTO PhanCaNhanVien VALUES(44,22,1,'2026-12-02'),(45,22,2,'2026-12-02'),(49,23,1,'2026-12-02');
SQL);
function check(bool $ok,string $message):void {if (!$ok) throw new RuntimeException($message);}
function refuse(Closure $fn):void {
    try {$fn();} catch (DomainException) {return;}
    throw new RuntimeException('Expected rejection');
}
$tz=new DateTimeZone('Asia/Ho_Chi_Minh');
$now=static fn()=>new DateTimeImmutable('2026-12-03 19:00:00',$tz);

require_once dirname(__DIR__).'/Service/LeaveManagementService.php';
$db->exec(<<<'SQL'
ALTER TABLE ChamCong ADD COLUMN GioRa TEXT;
ALTER TABLE PhienChamCong ADD COLUMN BoSungVao JSON;
ALTER TABLE PhienChamCong ADD COLUMN BoSungRa JSON;
CREATE TABLE lichnghichung(Ngay TEXT PRIMARY KEY,Ten TEXT,CapNhatBoi INT,CapNhatLuc TEXT);
CREATE TABLE phepnam(MaNV INT,Nam INT,ChinhSach TEXT,CapNhatBoi INT,CapNhatLuc TEXT, PRIMARY KEY(MaNV,Nam));
CREATE TABLE yeucaunhanvien(MaYeuCau INTEGER PRIMARY KEY,MaNV INT,Loai TEXT,TrangThai TEXT,TuNgay TEXT,DenNgay TEXT,DuLieu TEXT,TaoBoi INT,TaoLuc TEXT,XuLyBoi INT,XuLyLuc TEXT);
INSERT INTO PhanCaNhanVien VALUES(46,22,1,'2026-12-03'),(47,22,1,'2026-12-01');
SQL);
$svc=new LeaveManagementService($db,$now);
$dao = new LeaveManagementDAO($db);
$dao->recordEmployeeStart(22, new DateTimeImmutable('2016-01-01', $tz));
$nextYear = $svc->state('employee',22,2027);
check($svc->balance($nextYear,22,2027)['quota_twelfths']===0,'no allowance allocated for a future year');
refuse(fn()=>$svc->act('admin',0,9,['action'=>'quota_calculate','year'=>2026]));
$check=$svc->state('employee',22,2026);
check($svc->balance($check,22,2026)['quota_twelfths']===144,'active employee receives the full annual allowance');
check($svc->balance($svc->state('employee',23,2026),23,2026)['quota_twelfths']===144,'existing employee without a start record also receives 12 days');
$p=['action'=>'request_send','type'=>'correction','shift_id'=>44,'time_in'=>'08:01','time_out'=>'17:01','reason'=>'Camera offline'];
$svc->act('employee',22,5,$p);
refuse(fn()=>$svc->act('employee',23,6,$p));
$svc->act('admin',0,9,['action'=>'decide','id'=>1,'decision'=>'approved']);
$session=$db->query('SELECT GioVao,GioRa,BoSungVao,BoSungRa FROM PhienChamCong')->fetch();
check($session['GioVao']==='2026-12-02 08:01:00'&&$session['GioRa']==='2026-12-02 17:01:00','double approval wrote attendance');
check(json_decode($session['BoSungRa'],true)['actor_id']===9,'audit actor');
// Reject an impossible early check-in before a request can reach the queue.
$bad=['action'=>'request_send','type'=>'correction','shift_id'=>46,'time_in'=>'07:00','time_out'=>'17:00','reason'=>'Test rollback'];
refuse(fn()=>$svc->act('employee',22,5,$bad));
$svc->act('employee',22,5,array_replace($bad,['time_in'=>'08:10']));
$db->exec("CREATE TRIGGER force_checkout_failure BEFORE UPDATE OF GioRa ON PhienChamCong BEGIN SELECT RAISE(ABORT, 'forced test rollback'); END;");
try {
    $svc->act('admin',0,9,['action'=>'decide','id'=>2,'decision'=>'approved']);
    throw new RuntimeException('Approval should have failed.');
} catch (PDOException $e) {}
$db->exec('DROP TRIGGER force_checkout_failure');
check($db->query('SELECT COUNT(*) FROM PhienChamCong')->fetchColumn()===1,'no attendance from refused request');
check($db->query('SELECT TrangThai FROM yeucaunhanvien WHERE MaYeuCau=2')->fetchColumn()==='pending','status rollback');
$svc->act('employee',22,5,['action'=>'request_send','type'=>'leave','from'=>'2026-12-01','to'=>'2026-12-01','reason'=>'Personal']);
$svc->act('admin',0,9,['action'=>'decide','id'=>3,'decision'=>'approved']);
$x=LeaveManagementService::exclusions($db,'2026-12-01','2026-12-31',22);
check(isset($x['leave'][22]['2026-12-01']),'approved leave exclusion absent');
refuse(fn()=>$svc->act('admin',0,9,['action'=>'holiday_save','date'=>'2026-12-01','name'=>'Holiday']));
$svc->act('admin',0,9,['action'=>'holiday_save','date'=>'2026-12-03','name'=>'Holiday']);
refuse(fn()=>$svc->act('admin',0,9,['action'=>'decide','id'=>2,'decision'=>'approved']));
check(count($svc->state('employee',23,2026)['requests'])===0,'employee request privacy');
echo "PASS: isolated leave workflow\n";
$manual=new ManualAttendanceService($db,$now);
refuse(fn()=>$manual->add(22,'2026-12-01 08:00:00',null,'in','2026-12-01T08:05','Approved leave guard',9));
refuse(fn()=>$manual->add(22,'2026-12-03 08:00:00',null,'in','2026-12-03T08:05','Holiday guard',9));
$normal=['start'=>new DateTimeImmutable('2026-12-03T08:00:00+07:00'),'type'=>'THUONG'];
$overtime=['start'=>new DateTimeImmutable('2026-12-03T12:00:00+07:00'),'type'=>'TANG_CA'];
refuse(fn()=>LeaveManagementService::guardWorkPlan($db,22,['assignments'=>[$normal,$overtime]]));
LeaveManagementService::guardWorkPlan($db,22,['assignments'=>[$overtime]]);
echo "PASS: direct manual guard and mixed-type holiday plan\n";

$db->exec("UPDATE yeucaunhanvien SET TrangThai='cancelled' WHERE MaYeuCau=3");
$db->exec("INSERT INTO CaLamViec VALUES(3,'Holiday shift','08:00:00','17:00:00','TANG_CA'),(4,'Overlap','08:30:00','16:00:00','THUONG')");
$db->exec("INSERT INTO PhanCaNhanVien VALUES(50,23,1,'2026-11-30'),(51,23,3,'2026-12-01'),(52,23,1,'2026-12-02')");
$db->exec("DELETE FROM PhanCaNhanVien WHERE MaPhanCa=49");
$svc->act('admin',0,9,['action'=>'holiday_save','date'=>'2026-12-01','name'=>'Holiday worked']);
$dao->recordEmployeeStart(23, new DateTimeImmutable('2016-01-01', $tz));
$svc->act('employee',23,6,['action'=>'request_send','type'=>'leave','from'=>'2026-11-30','to'=>'2026-12-02','reason'=>'Around holiday']);
$svc->act('admin',0,9,['action'=>'decide','id'=>4,'decision'=>'approved']);
$svc->act('employee',23,6,['action'=>'request_send','type'=>'correction','shift_id'=>51,'time_in'=>'08:05','time_out'=>'17:00','reason'=>'Holiday correction']);
refuse(fn()=>$svc->act('employee',22,5,['action'=>'request_cancel','id'=>5]));
$db->exec("INSERT INTO PhanCaNhanVien VALUES(53,23,4,'2026-12-01')");
$svc->act('employee',23,6,['action'=>'request_cancel','id'=>5]);
check($db->query('SELECT TrangThai FROM yeucaunhanvien WHERE MaYeuCau=5')->fetchColumn()==='cancelled','withdrawal must not depend on loading current plans');
$db->exec("INSERT INTO PhanCaNhanVien VALUES(54,22,4,'2026-12-03')");
$svc->act('admin',0,9,['action'=>'decide','id'=>2,'decision'=>'rejected','note'=>'Conflicting roster']);
check($db->query('SELECT TrangThai FROM yeucaunhanvien WHERE MaYeuCau=2')->fetchColumn()==='rejected','reject must not depend on loading current plans');
$db->beginTransaction();
try {
  $svc->act('admin',0,9,['action'=>'holiday_save','date'=>'2026-12-06','name'=>'Unsupported nesting']);
  throw new RuntimeException('Nested mutation unexpectedly allowed');
} catch (LogicException $e) {}
check($db->inTransaction(),'foreign transaction must remain open');
$db->rollBack();
echo "PASS: holiday-work correction, withdrawal and reject even if roster changed, foreign transaction preserved\n";
