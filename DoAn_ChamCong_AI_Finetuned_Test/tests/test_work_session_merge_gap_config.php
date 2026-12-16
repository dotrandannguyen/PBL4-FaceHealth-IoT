<?php
declare(strict_types=1);
require_once __DIR__ . '/../Model/DAO/WorkSessionDAO.php';

$dao = new WorkSessionDAO();
if ($dao->mergeGapMinutes() !== 30) throw new RuntimeException('Gap must be 30 without a database.');
if (in_array('sqlite', PDO::getAvailableDrivers(), true)) {
    $pdo = new PDO('sqlite::memory:');
    $pdo->exec("CREATE TABLE CauHinhChamCong(MaCauHinh TEXT PRIMARY KEY,GiaTri TEXT NOT NULL)");
    $pdo->exec("INSERT INTO CauHinhChamCong VALUES('WORK_SESSION_MERGE_GAP_MINUTES', '15')");
    if ((new WorkSessionDAO($pdo))->mergeGapMinutes() !== 30) throw new RuntimeException('Old setting overrode fixed policy.');
}
$first = ['NgayLamViec'=>'2026-12-15','GioBatDau'=>'08:00','GioKetThuc'=>'09:00'];
$next = ['NgayLamViec'=>'2026-12-15','GioBatDau'=>'09:30','GioKetThuc'=>'10:00'];
if (count(WorkSessionPlanner::sessions([$first,$next])) !== 1) throw new RuntimeException('30 minutes must merge.');
$next['GioBatDau']='09:31';
if (count(WorkSessionPlanner::sessions([$first,$next])) !== 2) throw new RuntimeException('31 minutes must split.');
echo "PASS: fixed 30-minute threshold, 30/31 boundary.\n";