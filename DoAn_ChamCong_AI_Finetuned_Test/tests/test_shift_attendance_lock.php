<?php
declare(strict_types=1);
require_once __DIR__ . '/../Model/ShiftModel.php';
if (!in_array('sqlite', PDO::getAvailableDrivers(), true)) { fwrite(STDERR, "SKIP: PDO SQLite driver is unavailable.\n"); exit(2); }
$pdo=new PDO('sqlite::memory:',null,null,[PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION,PDO::ATTR_DEFAULT_FETCH_MODE=>PDO::FETCH_ASSOC]);
$pdo->exec(<<<'SQL'
CREATE TABLE VaiTro(MaVaiTro INTEGER PRIMARY KEY,TenVaiTro TEXT);
CREATE TABLE NhanVien(MaNV INTEGER PRIMARY KEY,HoTen TEXT,MaVaiTro INTEGER,DaXoa INTEGER DEFAULT 0);
CREATE TABLE CaLamViec(MaCa INTEGER PRIMARY KEY,GioBatDau TEXT,GioKetThuc TEXT,LoaiCa TEXT DEFAULT 'THUONG',TrangThai INTEGER);
CREATE TABLE PhanCaNhanVien(MaPhanCa INTEGER PRIMARY KEY AUTOINCREMENT,MaNV INTEGER,MaCa INTEGER,NgayLamViec TEXT,UNIQUE(MaNV,MaCa,NgayLamViec));
CREATE TABLE ChamCong(MaCC INTEGER PRIMARY KEY,MaNV INTEGER,GioVao TEXT,GioRa TEXT);
INSERT INTO VaiTro VALUES(1,'Quản trị viên'),(2,'Nhân viên');
INSERT INTO NhanVien VALUES(2,'A',2,0),(3,'B',2,0);
INSERT INTO CaLamViec VALUES
(1,'08:00:00','12:00:00','THUONG',1),
(2,'13:00:00','17:00:00','TANG_CA',1),
(3,'11:00:00','14:00:00','TANG_CA',1),
(4,'22:00:00','06:00:00','THUONG',1),
(5,'05:00:00','10:00:00','THUONG',1);
INSERT INTO PhanCaNhanVien(MaPhanCa,MaNV,MaCa,NgayLamViec) VALUES
(10,3,1,'2026-11-10'),(11,2,1,'2026-11-02'),(12,3,2,'2026-11-03');
INSERT INTO ChamCong VALUES(20,3,'2026-11-10 08:01:00',NULL),(21,3,'2026-11-11 08:00:00',NULL);
SQL);
$model=new ShiftModel($pdo);$checks=0;
$assert=static function(bool $c,string $m)use(&$checks):void{$checks++;if(!$c)throw new RuntimeException('FAIL: '.$m);};
$blocked=static function(callable $fn,string $label)use($assert):void{try{$fn();}catch(InvalidArgumentException $e){$assert(true,$label);return;}throw new RuntimeException('FAIL: '.$label);};
$ids=static function(int $employee,string $day)use($pdo):array{$q=$pdo->prepare('SELECT MaCa FROM PhanCaNhanVien WHERE MaNV=? AND NgayLamViec=? ORDER BY MaCa');$q->execute([$employee,$day]);return array_map('intval',$q->fetchAll(PDO::FETCH_COLUMN));};

$blocked(fn()=>$model->saveAssignment(3,2,'2026-11-10'),'attended day blocks late overtime add');
$assert($ids(3,'2026-11-10')===[1],'blocked overtime leaves original assignment');
$model->saveAssignment(3,1,'2026-11-10');$assert($ids(3,'2026-11-10')===[1],'exact duplicate is idempotent');
$blocked(fn()=>$model->saveAssignment(3,1,'2026-11-11'),'regular assignment cannot be added after attendance');
$blocked(fn()=>$model->updateAssignmentShift(10,2),'cannot replace attended assignment');
$assert($ids(3,'2026-11-10')===[1],'failed change preserves old row');

$model->saveAssignment(2,1,'2026-12-10');
$model->saveAssignment(2,2,'2026-12-10');
$assert($ids(2,'2026-12-10')===[1,2],'regular and non-overlapping overtime coexist same day');
$blocked(fn()=>$model->saveAssignment(2,3,'2026-12-10'),'overlapping same-day shift rejected');
$assert($ids(2,'2026-12-10')===[1,2],'overlap rejection does not alter schedules');
$model->saveAssignment(2,4,'2026-12-11');
$blocked(fn()=>$model->saveAssignment(2,5,'2026-12-12'),'overnight overlap into next workday rejected');

$before=$ids(2,'2026-12-17');
$blocked(fn()=>$model->bulkAssign([2,3],2,'2026-11-10','2026-11-10',[2]),'bulk fails on attended employee and rolls back');
$assert($ids(2,'2026-11-10')===[],'bulk transaction removes earlier valid insert');
$assert($ids(3,'2026-11-10')===[1],'bulk rollback preserves existing schedule');

$blocked(fn()=>$model->copyWeek('2026-11-02','2026-11-09'),'copy week rolls back when a target has attendance');
$assert($ids(2,'2026-11-09')===[],'copy week rollback removes earlier target rows');
$assert($ids(3,'2026-11-10')===[1],'copy week preserves existing schedule');

$model->saveAssignment(2,1,'2026-12-17');
$result=$model->bulkAssign([2],2,'2026-12-17','2026-12-17',[4]);
$assert($result['created']===1 && $ids(2,'2026-12-17')===[1,2],'bulk adds second non-overlapping shift rather than overwriting');
echo "PASS: {$checks} multi-shift, overlap, attendance lock and transaction rollback assertions.\n";
