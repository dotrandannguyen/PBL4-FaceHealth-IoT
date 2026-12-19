<?php
declare(strict_types=1);

require_once dirname(__DIR__).'/Service/WorkSessionAttendanceService.php';
require_once dirname(__DIR__).'/Service/WorkSessionReportService.php';
require_once dirname(__DIR__).'/Model/DAO/ShiftDAO.php';
require_once dirname(__DIR__).'/Model/DAO/DashboardDAO.php';
require_once dirname(__DIR__).'/Model/DAO/MyDAO.php';

function ensure(bool $condition,string $message):void{if(!$condition)throw new RuntimeException($message);}
$tz=new DateTimeZone('Asia/Ho_Chi_Minh');$pdo=new PDO('sqlite::memory:');$pdo->setAttribute(PDO::ATTR_ERRMODE,PDO::ERRMODE_EXCEPTION);$pdo->setAttribute(PDO::ATTR_DEFAULT_FETCH_MODE,PDO::FETCH_ASSOC);
$schema=[
 'CREATE TABLE VaiTro(MaVaiTro INTEGER PRIMARY KEY,TenVaiTro TEXT NOT NULL)',
 'CREATE TABLE NhanVien(MaNV INTEGER PRIMARY KEY,HoTen TEXT NOT NULL,MaVaiTro INTEGER NOT NULL,DaXoa INTEGER NOT NULL DEFAULT 0)',
 'CREATE TABLE ThietBi(MaTB INTEGER PRIMARY KEY,TenTB TEXT)',
 'CREATE TABLE CaLamViec(MaCa INTEGER PRIMARY KEY,TenCa TEXT,GioBatDau TEXT,GioKetThuc TEXT,LoaiCa TEXT,TrangThai INTEGER)',
 'CREATE TABLE PhanCaNhanVien(MaPhanCa INTEGER PRIMARY KEY,MaNV INTEGER,MaCa INTEGER,NgayLamViec TEXT)',
 'CREATE TABLE ChamCong(MaCC INTEGER PRIMARY KEY,MaNV INTEGER,GioVao TEXT,GioRa TEXT,MaTB INTEGER,MaCa INTEGER,AnhVao BLOB,AnhRa BLOB)',
 'CREATE TABLE CauHinhChamCong(MaCauHinh TEXT PRIMARY KEY,GiaTri TEXT)',
 'CREATE TABLE PhienChamCong(MaPhien INTEGER PRIMARY KEY AUTOINCREMENT,MaNV INTEGER,MaTB INTEGER,DuKienVao TEXT,DuKienRa TEXT,GioVao TEXT,GioRa TEXT,AnhVao BLOB,AnhRa BLOB,TrangThai TEXT,MaCCGoc INTEGER,TaoLuc TEXT DEFAULT CURRENT_TIMESTAMP)',
 'CREATE TABLE PhienChamCongDot(MaDot INTEGER PRIMARY KEY AUTOINCREMENT,MaPhien INTEGER,GioVao TEXT,GioRa TEXT,AnhVao BLOB,AnhRa BLOB)',
 'CREATE TABLE PhienChamCongPhanCa(MaPhien INTEGER,MaPhanCa INTEGER,PRIMARY KEY(MaPhien,MaPhanCa))',
];foreach($schema as $sql)$pdo->exec($sql);
$pdo->exec("INSERT INTO VaiTro VALUES(2,'Nhân viên'); INSERT INTO NhanVien VALUES(22,'Fixture Employee',2,0); INSERT INTO ThietBi VALUES(1,'Fixture'); INSERT INTO CauHinhChamCong VALUES('WORK_SESSION_MERGE_GAP_MINUTES','30');");
$pdo->exec("INSERT INTO CaLamViec VALUES(1,'Hành chính','08:00:00','17:00:00','THUONG',1),(2,'Tăng ca','17:00:00','19:00:00','TANG_CA',1),(3,'Đêm','22:00:00','06:00:00','THUONG',1),(4,'Tăng ca liền','06:00:00','08:00:00','TANG_CA',1)");
$pdo->exec("INSERT INTO PhanCaNhanVien VALUES(101,22,1,'2026-12-03'),(103,22,3,'2026-12-03'),(104,22,4,'2026-12-04')");
ensure(WorkSessionDAO::schemaAvailable($pdo),'fixture ledger schema must be detected');
$now='2026-12-03 08:00:00';$service=new WorkSessionAttendanceService($pdo,$tz,15,720,0,static function()use(&$now,$tz){return new DateTimeImmutable($now,$tz);});
$result=$service->process(22,1,'fixture-jpeg','CHECK_IN');ensure($result['action']==='checkin','initial check-in should create one session');
$again=new WorkSessionAttendanceService($pdo,$tz,15,720,0,static fn()=>new DateTimeImmutable('2026-12-03 08:00:20',$tz));$againResult=$again->process(22,1,'fixture-jpeg','CHECK_IN');ensure($againResult['action']==='active','continuous recognition must not toggle to checkout');
$beforeOt=$pdo->query('SELECT DuKienRa FROM PhienChamCong WHERE MaPhien='.(int)$result['MaPhien'])->fetchColumn();ensure($beforeOt==='2026-12-03 17:00:00','initial regular session should end at the assigned regular shift');
$now='2026-12-03 16:50:00';
(new ShiftDAO($pdo))->saveAssignment(22,2,'2026-12-03');
$afterOt=$pdo->query('SELECT DuKienRa FROM PhienChamCong WHERE MaPhien='.(int)$result['MaPhien'])->fetchColumn();ensure($afterOt==='2026-12-03 19:00:00','adding connected overtime must extend the open session');
$legacyMirror=$pdo->prepare('INSERT INTO ChamCong(MaCC,MaNV,GioVao,GioRa,MaTB,MaCa,AnhVao,AnhRa) VALUES(1,22,:in,NULL,1,1,:image,NULL)');$legacyMirror->execute(['in'=>'2026-12-03 08:00:00','image'=>'fixture-jpeg']);
$shiftDao=new ShiftDAO($pdo);ensure($shiftDao->countUsage(1)['attendance']===1,'legacy attendance mirror and linked session must count as one usage, not two');
$shiftView=array_values(array_filter($shiftDao->findAll(),static fn($row)=>(int)$row['MaCa']===1))[0]??null;ensure($shiftView!==null&&(int)$shiftView['SoChamCong']===1,'shift management usage count must include a session without double-counting its legacy mirror');
ensure($shiftDao->updateShift(1,'Hành chính','08:30:00','17:00:00')==='time_locked','shift times must remain locked once the new work-session ledger references the shift');
$unassign=$shiftDao->unassignAssignment(101);ensure($unassign['status']==='attendance_exists','an assignment linked to a work session must not be deleted');
$updateBlocked=false;try{$shiftDao->updateAssignmentShift(101,2);}catch(InvalidArgumentException $e){$updateBlocked=true;}ensure($updateBlocked,'a work-session-linked assignment must not be moved to another shift');
ensure($shiftDao->deleteShift(1)==='used','a shift referenced by legacy or session attendance must not be deleted');
$now='2026-12-03 18:59:59';$blockedOut=$service->process(22,1,'fixture-early-out','CHECK_OUT');ensure(($blockedOut['status']??'')==='error','checkout before end must not write');
ensure(!(new WorkSessionDAO($pdo))->close((int)$result['MaPhien'],new DateTimeImmutable('2026-12-03 18:59:59',$tz),null),'storage must not write a checkout before the scheduled end');
$now='2026-12-03 19:00:00';$checkout=$service->process(22,1,'fixture-jpeg-out','CHECK_OUT');ensure($checkout['action']==='checkout','explicit checkout should close the session');
$report=(new WorkSessionReportService($pdo,$tz,static fn()=>new DateTimeImmutable('2026-12-03 19:01:00',$tz)))->page('2026-12-03','2026-12-03',22,null,null,20,0);
$workedRows=array_values(array_filter($report['rows'],static fn($r)=>$r['MaPhien']!==null));ensure(count($workedRows)===1,'two adjacent assignments must render as one persisted work session');ensure($workedRows[0]['TenCa']==='Hành chính + Tăng ca','session history should display linked regular and overtime shifts');ensure($workedRows[0]['OvertimeSeconds']===7200,'overtime duration should be allocated from actual overlap');ensure($workedRows[0]['GioRa']==='2026-12-03 19:00:00','history should preserve actual checkout');

// Previous-day overnight shift is included in the next day's recognition window and merges its adjacent OT.
$pdo->exec('DELETE FROM PhienChamCongPhanCa; DELETE FROM PhienChamCongDot; DELETE FROM PhienChamCong;');
$now='2026-12-04 00:08:00';$overnight=$service->process(22,1,'fixture-night','CHECK_IN');ensure($overnight['action']==='checkin','post-midnight check-in should use the prior date overnight schedule');
$nightRow=$pdo->query('SELECT DuKienVao,DuKienRa FROM PhienChamCong ORDER BY MaPhien DESC LIMIT 1')->fetch();ensure($nightRow['DuKienVao']==='2026-12-03 22:00:00'&&$nightRow['DuKienRa']==='2026-12-04 08:00:00','overnight and adjoining OT should produce correct planned session bounds');
$nightSessionId=(int)$overnight['MaPhien'];$now='2026-12-04 07:59:59';$blockedNight=$service->process(22,1,'fixture-night-out','CHECK_OUT');ensure(($blockedNight['status']??'')==='error','merged overnight and adjacent overtime cannot close before the final planned end');

// Missing-out is closed as a status before a later valid session is accepted.
$stmt=$pdo->prepare("UPDATE PhienChamCong SET DuKienRa='2026-12-04 08:00:00' WHERE MaPhien=:id");$stmt->execute(['id'=>$nightSessionId]);
$now='2026-12-04 21:00:00';
$pdo->exec("INSERT INTO CaLamViec VALUES(5,'Tối','21:00:00','23:00:00','THUONG',1); INSERT INTO PhanCaNhanVien(MaNV,MaCa,NgayLamViec) VALUES(22,5,'2026-12-04')");
$later=new WorkSessionAttendanceService($pdo,$tz,15,720,0,static fn()=>new DateTimeImmutable('2026-12-04 21:00:00',$tz));$laterResult=$later->process(22,1,'fixture-later','CHECK_IN');ensure($laterResult['action']==='checkin','next valid schedule should start after overdue open session is marked missing out');
$stmt=$pdo->prepare('SELECT TrangThai FROM PhienChamCong WHERE MaPhien=:id');$stmt->execute(['id'=>$nightSessionId]);$status=$stmt->fetchColumn();ensure($status==='MISSING_OUT','stale session must be marked missing-out and never receive a fabricated checkout');
$dashboard=(new DashboardDAO($pdo))->findOverview('2026-12-03');ensure(count($dashboard['weekly'])===7,'dashboard should return seven ledger-based daily buckets');ensure($dashboard['summary']['assigned_today']===1,'dashboard should summarize distinct scheduled people from the ledger');ensure(count(array_filter($dashboard['attendance'],static fn($row)=>!empty($row['Timeline'])))>=1,'dashboard rows should include the schedule timeline');
$myDao=new MyDAO($pdo);$history=$myDao->findAttendanceHistory(22,'2026-12-03','2026-12-04',20,0);ensure(count($history)>=2,'employee self-service history should read scheduled work sessions');$evidenceRow=array_values(array_filter($history,static fn($r)=>($r['HasImageIn']??0)===1&&($r['MaCC']??null)!==null))[0]??null;ensure($evidenceRow!==null,'self-service history should expose persisted session evidence metadata');ensure($myDao->findOwnedEvidence($nightSessionId,22,'in',true)==='fixture-night','employee may retrieve their own session evidence');ensure($myDao->findOwnedEvidence($nightSessionId,99,'in',true)===null,'session evidence must remain isolated by employee identity');ensure(!empty($myDao->findToday(22,'2026-12-04')['sessions']),'employee today view should include overnight/next-day sessions');


// Kiosk AUTO derives the next event from assigned work sessions: separated shifts need four events.
$pdo->exec("DELETE FROM PhienChamCongPhanCa; DELETE FROM PhienChamCongDot; DELETE FROM PhienChamCong; DELETE FROM PhanCaNhanVien; DELETE FROM CaLamViec;");
$pdo->exec("INSERT INTO CaLamViec VALUES(10,'Sáng','08:00:00','12:00:00','THUONG',1),(11,'Chiều','12:31:00','17:00:00','THUONG',1)");
$pdo->exec("INSERT INTO PhanCaNhanVien VALUES(201,22,10,'2026-12-03'),(202,22,11,'2026-12-03')");
$now='2026-12-03 08:00:00';
$auto=new WorkSessionAttendanceService($pdo,$tz,15,720,0,static function()use(&$now,$tz){return new DateTimeImmutable($now,$tz);});
$events=[];
$events[]=$auto->process(22,1,'in-1','AUTO')['action'];
$now='2026-12-03 08:00:20';
$events[]=$auto->process(22,1,'repeat','AUTO')['action'];
$now='2026-12-03 12:00:01';
$events[]=$auto->process(22,1,'out-1','AUTO')['action'];
$now='2026-12-03 12:31:00';
$events[]=$auto->process(22,1,'in-2','AUTO')['action'];
$now='2026-12-03 17:00:00';
$events[]=$auto->process(22,1,'out-2','AUTO')['action'];
ensure($events===['checkin','active','checkout','checkin','checkout'],'separated sessions must automatically resolve to in/out + in/out');
ensure((int)$pdo->query('SELECT COUNT(*) FROM PhienChamCong')->fetchColumn()===2,'two separated shifts create two attendance sessions');

$pdo->exec("DELETE FROM PhienChamCongPhanCa; DELETE FROM PhienChamCongDot; DELETE FROM PhienChamCong; DELETE FROM PhanCaNhanVien; DELETE FROM CaLamViec;");
$pdo->exec("INSERT INTO CaLamViec VALUES(12,'Sáng','08:00:00','12:00:00','THUONG',1),(13,'Chiều liền','12:30:00','17:00:00','TANG_CA',1)");
$pdo->exec("INSERT INTO PhanCaNhanVien VALUES(203,22,12,'2026-12-03'),(204,22,13,'2026-12-03')");
$now='2026-12-03 08:00:00';
$mergedIn=$auto->process(22,1,'in-merged','AUTO');
ensure($mergedIn['action']==='checkin','a 30-minute gap is grouped into one check-in session');
$now='2026-12-03 12:00:00';
$mergedBoundary=$auto->process(22,1,'boundary','AUTO');
ensure($mergedBoundary['action']==='active','the merged session does not require a scan at the shift boundary');
$now='2026-12-03 17:00:00';
$mergedOut=$auto->process(22,1,'out-merged','AUTO');
ensure($mergedOut['action']==='checkout','the merged session ends with one automatic checkout');
ensure((int)$pdo->query('SELECT COUNT(*) FROM PhienChamCong')->fetchColumn()===1,'merged adjacent shifts create one attendance session');

// Reporting owns an overnight duty on its planned start date; the Today panel can show carry-in.
$pdo->exec("DELETE FROM PhienChamCongPhanCa; DELETE FROM PhienChamCongDot; DELETE FROM PhienChamCong; DELETE FROM PhanCaNhanVien; DELETE FROM CaLamViec");
$pdo->exec("INSERT INTO CaLamViec VALUES
    (31,'Night','22:00:00','06:00:00','THUONG',1),
    (32,'Morning','08:00:00','12:00:00','THUONG',1),
    (33,'Additional shift','12:15:00','16:00:00','TANG_CA',1)");
$pdo->exec("INSERT INTO PhanCaNhanVien VALUES
    (301,22,31,'2026-11-30'),(302,22,32,'2026-12-02'),(303,22,33,'2026-12-02'),
    (304,22,32,'2026-12-03'),(305,22,33,'2026-12-03'),(306,22,32,'2026-12-04'),
    (307,22,32,'2026-12-05')");
$pdo->exec("INSERT INTO PhienChamCong(MaPhien,MaNV,MaTB,DuKienVao,DuKienRa,GioVao,GioRa,TrangThai) VALUES
    (400,22,1,'2026-11-30 22:00:00','2026-12-01 06:00:00','2026-11-30 22:00:00','2026-12-01 06:00:00','CLOSED'),
    (401,22,1,'2026-12-02 08:00:00','2026-12-02 12:00:00','2026-12-02 08:00:00','2026-12-02 12:00:00','CLOSED')");
$pdo->exec("INSERT INTO PhienChamCongPhanCa VALUES (400,301),(401,302)");
$pdo->exec("CREATE TABLE lichnghichung(Ngay TEXT,Ten TEXT);
    CREATE TABLE phepnam(MaNV INTEGER,Nam INTEGER,ChinhSach TEXT);
    CREATE TABLE yeucaunhanvien(MaNV INTEGER,Loai TEXT,TrangThai TEXT,TuNgay TEXT,DenNgay TEXT,DuLieu TEXT);
    INSERT INTO lichnghichung VALUES ('2026-12-03','Holiday')");
$req=$pdo->prepare("INSERT INTO yeucaunhanvien VALUES (22,'leave','approved','2026-12-04','2026-12-04',?)");
$req->execute([json_encode(['days'=>['2026-12-04']],JSON_THROW_ON_ERROR)]);
$reader=new WorkSessionReportService($pdo,$tz,static fn()=>new DateTimeImmutable('2026-12-05 10:00:00',$tz));
$dec=$reader->page('2026-12-01','2026-12-05',22,null,null,100,0);
ensure($reader->page('2026-11-30','2026-11-30',22,null,null,100,0)['rows'][0]['MaPhien']===400,'overnight duty counted on planned start');
ensure($reader->page('2026-12-01','2026-12-01',22,null,null,100,0)['total']===0,'next-day history does not double-count overnight duty');
ensure($reader->page('2026-12-01','2026-12-01',22,null,null,100,0,true)['rows'][0]['MaPhien']===400,'Today can still display overnight carry-in');
ensure($dec['total']===6 && $dec['summary']['missing_due']===2,'adjacent uncovered shifts stay visible; leave, holiday and in-progress shift are not missing');
$entries=array_column($dec['rows'],'TrangThaiVao','DuKienVao');
ensure($entries['2026-12-02 12:15:00']==='Vắng ca','adjacent unlinked session is visible and absent');
$todayCard=(new MyDAO($pdo))->findToday(22,'2026-12-02');
ensure($todayCard['shift']['TenCa']==='Morning' && $todayCard['shift']['TrangThaiChung']==='Hoàn thành'
    && $todayCard['attendance']['MaCC']===401,'Today headline, status and evidence show the same session even with a second absent shift');
ensure($entries['2026-12-03 08:00:00']==='Nghỉ chung' && $entries['2026-12-03 12:15:00']==='Vắng ca','regular holiday shift and required holiday overtime stay distinct');
ensure($entries['2026-12-04 08:00:00']==='Nghỉ phép' && $entries['2026-12-05 08:00:00']==='Chưa chấm vào','approved leave and ongoing shift are not absence');
ensure($reader->page('2026-12-01','2026-12-05',22,null,'anomalous',100,0)['total']===2,'anomaly filter excludes covered and ongoing shift');
$calendar=MonthlyAttendanceSummary::forEmployee(MonthlyAttendanceSummary::loadExclusions($pdo,'2026-12-01','2026-12-05',22),22);
$totals=MonthlyAttendanceSummary::build($dec['rows'],'2026-12-01','2026-12-05',new DateTimeImmutable('2026-12-05 10:00:00',$tz),$calendar);
ensure($totals['absent']===2 && $totals['leave_days']===1 && $totals['worked_seconds']===14400,'monthly totals agree with period report');

// Adding a separated later shift on a day whose earlier session is already CLOSED creates an independent 2nd session.
$pdo->exec("DELETE FROM PhienChamCongPhanCa; DELETE FROM PhienChamCongDot; DELETE FROM PhienChamCong; DELETE FROM PhanCaNhanVien; DELETE FROM CaLamViec;");
$pdo->exec("INSERT INTO CaLamViec VALUES(50,'Hành chính','08:00:00','17:00:00','THUONG',1),(51,'Quá gần','17:15:00','19:00:00','TANG_CA',1),(52,'Ca tối riêng','19:50:00','23:50:00','TANG_CA',1)");
$pdo->exec("INSERT INTO PhanCaNhanVien VALUES(501,22,50,'2026-12-19')");
$pdo->exec("INSERT INTO PhienChamCong(MaPhien,MaNV,MaTB,DuKienVao,DuKienRa,GioVao,GioRa,AnhVao,AnhRa,TrangThai) VALUES(500,22,1,'2026-12-19 08:00:00','2026-12-19 17:00:00','2026-12-19 14:59:46','2026-12-19 17:47:41','in-day','out-day','CLOSED')");
$pdo->exec("INSERT INTO PhienChamCongPhanCa VALUES(500,501)");
$shiftDaoSep = new ShiftDAO($pdo);
$tooCloseRejected = false;
try { $shiftDaoSep->saveAssignment(22, 51, '2026-12-19'); } catch (InvalidArgumentException $e) { $tooCloseRejected = true; }
ensure($tooCloseRejected, 'shift within merge gap of a closed session must still be rejected');
$shiftDaoSep->saveAssignment(22, 52, '2026-12-19');
$now = '2026-12-19 19:50:00';
$sepAuto = new WorkSessionAttendanceService($pdo, $tz, 15, 720, 0, static function () use (&$now, $tz) { return new DateTimeImmutable($now, $tz); });
$sepIn = $sepAuto->process(22, 1, 'in-evening', 'AUTO');
ensure($sepIn['action'] === 'checkin' && (int)$sepIn['MaPhien'] !== 500, 'later separated shift must open a second independent session');
$now = '2026-12-19 23:50:00';
$sepOut = $sepAuto->process(22, 1, 'out-evening', 'AUTO');
ensure($sepOut['action'] === 'checkout' && (int)$sepOut['MaPhien'] === (int)$sepIn['MaPhien'], 'second session must close independently with its own checkout');
ensure((int)$pdo->query('SELECT COUNT(*) FROM PhienChamCong')->fetchColumn() === 2, 'both closed shifts must exist as two independent sessions');
$secondRow = $pdo->query('SELECT AnhVao, AnhRa, TrangThai FROM PhienChamCong WHERE MaPhien=' . (int)$sepIn['MaPhien'])->fetch();
ensure($secondRow['AnhVao'] === 'in-evening' && $secondRow['AnhRa'] === 'out-evening' && $secondRow['TrangThai'] === 'CLOSED', 'second session must keep its own check-in/out evidence images');

echo "PASS: session check-in/out, automatic two/four-event shift handling, repeated-frame guard, merged regular/overtime report, post-midnight session, stale missing-out recovery, dashboard summary, separated later shift assignment (SQLite isolated fixture)\n";
