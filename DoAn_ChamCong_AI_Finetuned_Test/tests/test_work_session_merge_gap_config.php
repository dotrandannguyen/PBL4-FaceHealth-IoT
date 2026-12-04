<?php
declare(strict_types=1);
require_once __DIR__ . '/../Model/DAO/ShiftDAO.php';
$pdo = new PDO('sqlite::memory:');
$dao = new ShiftDAO($pdo);
if ($dao->getWorkSessionMergeGapMinutes() !== 30) throw new RuntimeException('missing migration fallback');
$pdo->exec("CREATE TABLE CauHinhChamCong(MaCauHinh TEXT PRIMARY KEY,GiaTri TEXT NOT NULL)");
$pdo->exec("INSERT INTO CauHinhChamCong VALUES('WORK_SESSION_MERGE_GAP_MINUTES','30')");
$dao->saveWorkSessionMergeGapMinutes(15);
if ($dao->getWorkSessionMergeGapMinutes() !== 15) throw new RuntimeException('configuration persistence failed');
try { $dao->saveWorkSessionMergeGapMinutes(1441); throw new RuntimeException('out of range accepted'); }
catch (InvalidArgumentException) {}
echo "PASS: merge-gap default, persistence, and range validation.\n";
