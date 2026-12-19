<?php
declare(strict_types=1);
require_once dirname(__DIR__).'/Service/ManualAttendanceService.php';
require_once dirname(__DIR__).'/Service/WorkSessionReportService.php';
require_once dirname(__DIR__).'/Service/MonthlyAttendanceSummary.php';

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
$svc=new ManualAttendanceService($db,$now);
check(!ManualAttendanceService::available($db),'needs migration');
refuse(fn()=>$svc->add(22,'2026-12-02 08:00:00',null,'in','2026-12-02T08:05','Camera offline',9));
$db->exec('ALTER TABLE PhienChamCong ADD COLUMN BoSungVao JSON; ALTER TABLE PhienChamCong ADD COLUMN BoSungRa JSON');
check(ManualAttendanceService::available($db),'feature should be available');
$day='2026-12-02 08:00:00';
refuse(fn()=>$svc->add(22,$day,null,'out','2026-12-02T17:00','No check-in',9));
refuse(fn()=>$svc->add(22,$day,null,'in','2026-12-02T08:05','x',9));
refuse(fn()=>$svc->add(22,$day,null,'in','2026-12-02T07:00','Hours outside shift',9));
$svc->add(22,$day,null,'in','2026-12-02T08:05','Camera offline',9);
$id=(int)$db->query('SELECT MaPhien FROM PhienChamCong')->fetchColumn();
check($db->query('SELECT TrangThai FROM PhienChamCong')->fetchColumn()==='MISSING_OUT','historical check-in must not become open kiosk session');
refuse(fn()=>$svc->add(22,$day,null,'in','2026-12-02T09:00','Overwrite in',9));
refuse(fn()=>$svc->add(23,$day,$id,'out','2026-12-02T17:00','Wrong employee',9));
refuse(fn()=>$svc->add(22,$day,$id,'out','2026-12-02T08:00','Before check-in',9));
refuse(fn()=>$svc->add(22,$day,$id,'out','2026-12-02T16:59','Before scheduled end',8));
$svc->add(22,$day,$id,'out','2026-12-02T17:00','Sensor unavailable',8);
refuse(fn()=>$svc->add(22,$day,$id,'out','2026-12-02T17:30','Overwrite out',8));
$entry=$db->query('SELECT GioVao,GioRa,BoSungVao,BoSungRa FROM PhienChamCong')->fetch();
check($entry['GioVao']==='2026-12-02 08:05:00' && $entry['GioRa']==='2026-12-02 17:00:00','timestamps must not change on overwrite');
check(json_decode($entry['BoSungVao'],true)['actor_id']===9 && json_decode($entry['BoSungRa'],true)['reason']==='Sensor unavailable','audit missing');
$report=new WorkSessionReportService($db,$tz,$now);
$rows=$report->page('2026-12-01','2026-12-31',22,null,null,10,0)['rows'];
$total=MonthlyAttendanceSummary::build($rows,'2026-12-01','2026-12-31',$now());
check($total['work_days']===1 && $total['worked_seconds']===32100 && $total['absent']===1,'real report/summary must reflect this update');
$night='2026-12-02 22:00:00';
$svc->add(22,$night,null,'in','2026-12-03T00:05','Overnight check-in',9);
$nightId=(int)$db->query('SELECT MAX(MaPhien) FROM PhienChamCong')->fetchColumn();
$svc->add(22,$night,$nightId,'out','2026-12-03T06:00','Overnight check-out',9);
check((int)$db->query("SELECT COUNT(*) FROM PhienChamCong WHERE TrangThai='CLOSED'")->fetchColumn()===2,'overnight should close');
$db->exec("INSERT INTO ChamCong VALUES(1,23,'2026-12-02 08:00:00')");
refuse(fn()=>$svc->add(23,$day,null,'in','2026-12-02T08:01','Legacy duplication',9));
echo "PASS: guarded append, audit, overnight shifts, monthly totals, no duplicate legacy or normalized punch.\n";
