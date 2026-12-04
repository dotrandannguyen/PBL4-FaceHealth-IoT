<?php
declare(strict_types=1);
require_once __DIR__ . '/../Database/Database.php';

final class WorkSessionDAO
{
    public function __construct(private ?PDO $pdo = null) {}
    private function db(): PDO { return $this->pdo ?? Database::getConnection(); }

    public static function schemaAvailable(PDO $pdo): bool
    {
        $tables=['PhienChamCong','PhienChamCongDot','PhienChamCongPhanCa','CauHinhChamCong'];
        if($pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='sqlite'){
            $q=$pdo->prepare("SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?");
            $n=0;foreach($tables as $t){$q->execute([$t]);$n+=(int)$q->fetchColumn();}return $n===count($tables);
        }
        $q=$pdo->prepare("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN ('PhienChamCong','PhienChamCongDot','PhienChamCongPhanCa','CauHinhChamCong')");
        $q->execute();return (int)$q->fetchColumn()===count($tables);
    }

    public function mergeGapMinutes(): int
    {
        $q=$this->db()->prepare('SELECT GiaTri FROM CauHinhChamCong WHERE MaCauHinh=:key');
        $q->execute(['key'=>'WORK_SESSION_MERGE_GAP_MINUTES']);$v=$q->fetchColumn();
        return $v!==false&&ctype_digit((string)$v)&& (int)$v<=1440?(int)$v:30;
    }

    public function employeeIsActive(int $id): bool
    {
        $pdo=$this->db();$active=Database::activeEmployeePredicate('NV',$pdo);
        $q=$pdo->prepare('SELECT 1 FROM NhanVien NV WHERE NV.MaNV=:id AND '.$active.' LIMIT 1');$q->execute(['id'=>$id]);return $q->fetchColumn()!==false;
    }

    public function assignments(int $employeeId,string $from,string $to): array
    {
        $pdo=$this->db();$active=Database::activeEmployeePredicate('NV',$pdo);
        $q=$pdo->prepare("SELECT PCN.MaPhanCa,PCN.MaCa,PCN.NgayLamViec,CLV.TenCa,CLV.GioBatDau,CLV.GioKetThuc,CLV.LoaiCa,NV.HoTen FROM PhanCaNhanVien PCN JOIN CaLamViec CLV ON CLV.MaCa=PCN.MaCa JOIN NhanVien NV ON NV.MaNV=PCN.MaNV WHERE PCN.MaNV=:employee AND PCN.NgayLamViec BETWEEN :from_date AND :to_date AND {$active} ORDER BY PCN.NgayLamViec,CLV.GioBatDau,PCN.MaPhanCa");
        $q->execute(['employee'=>$employeeId,'from_date'=>$from,'to_date'=>$to]);return $q->fetchAll(PDO::FETCH_ASSOC)?:[];
    }

    /** Read rows needed by the history report; this method never writes. */
    public function reportAssignments(string $fromDate,string $toDate,?int $employeeId=null,?string $keyword=null): array
    {
        $pdo=$this->db();$active=Database::activeEmployeePredicate('NV',$pdo);
        $cast=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='sqlite'?'TEXT':'CHAR';
        $sql="SELECT PCN.MaPhanCa,PCN.MaNV,NV.HoTen,PCN.MaCa,CLV.TenCa,CLV.GioBatDau,CLV.GioKetThuc,CLV.LoaiCa,PCN.NgayLamViec
            FROM PhanCaNhanVien PCN JOIN NhanVien NV ON NV.MaNV=PCN.MaNV JOIN CaLamViec CLV ON CLV.MaCa=PCN.MaCa
            WHERE PCN.NgayLamViec BETWEEN :from_date AND :to_date AND {$active}";
        $params=['from_date'=>$fromDate,'to_date'=>$toDate];
        if($employeeId!==null){$sql.=' AND PCN.MaNV=:employee_id';$params['employee_id']=$employeeId;}
        if($keyword!==null&&trim($keyword)!==''){$sql.=" AND (CAST(PCN.MaNV AS {$cast}) LIKE :keyword_id OR NV.HoTen LIKE :keyword_name)";$term='%'.trim($keyword).'%';$params['keyword_id']=$term;$params['keyword_name']=$term;}
        $sql.=' ORDER BY PCN.NgayLamViec,PCN.MaNV,CLV.GioBatDau,PCN.MaPhanCa';
        $q=$pdo->prepare($sql);$q->execute($params);return $q->fetchAll(PDO::FETCH_ASSOC)?:[];
    }

    /** Read persisted session headers for the selected range, including overnight starts on the preceding date. */
    public function reportSessions(string $fromDate,string $toDate,?int $employeeId=null,?string $keyword=null): array
    {
        $pdo=$this->db();$active=Database::activeEmployeePredicate('NV',$pdo);$cast=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='sqlite'?'TEXT':'CHAR';
        $sql="SELECT P.MaPhien,P.MaNV,NV.HoTen,P.MaTB,P.DuKienVao,P.DuKienRa,P.GioVao,P.GioRa,P.TrangThai,
                    CASE WHEN LENGTH(COALESCE(P.AnhVao,''))>0 THEN 1 ELSE 0 END AS HasImageIn,
                    CASE WHEN LENGTH(COALESCE(P.AnhRa,''))>0 THEN 1 ELSE 0 END AS HasImageOut
              FROM PhienChamCong P JOIN NhanVien NV ON NV.MaNV=P.MaNV
              WHERE DATE(COALESCE(P.DuKienVao,P.GioVao)) BETWEEN :from_date AND :to_date AND {$active}";
        $params=['from_date'=>$fromDate,'to_date'=>$toDate];
        if($employeeId!==null){$sql.=' AND P.MaNV=:employee_id';$params['employee_id']=$employeeId;}
        if($keyword!==null&&trim($keyword)!==''){$sql.=" AND (CAST(P.MaNV AS {$cast}) LIKE :keyword_id OR NV.HoTen LIKE :keyword_name)";$term='%'.trim($keyword).'%';$params['keyword_id']=$term;$params['keyword_name']=$term;}
        $sql.=' ORDER BY COALESCE(P.GioVao,P.DuKienVao) DESC,P.MaPhien DESC';
        $q=$pdo->prepare($sql);$q->execute($params);return $q->fetchAll(PDO::FETCH_ASSOC)?:[];
    }

    public function sessionAssignments(int $sessionId): array
    {
        $q=$this->db()->prepare('SELECT PCN.MaPhanCa,PCN.MaNV,PCN.MaCa,PCN.NgayLamViec,CLV.TenCa,CLV.GioBatDau,CLV.GioKetThuc,CLV.LoaiCa FROM PhienChamCongPhanCa L JOIN PhanCaNhanVien PCN ON PCN.MaPhanCa=L.MaPhanCa JOIN CaLamViec CLV ON CLV.MaCa=PCN.MaCa WHERE L.MaPhien=:id ORDER BY PCN.NgayLamViec,CLV.GioBatDau,PCN.MaPhanCa');
        $q->execute(['id'=>$sessionId]);return $q->fetchAll(PDO::FETCH_ASSOC)?:[];
    }

    public function sessionSegments(int $sessionId): array
    {
        $q=$this->db()->prepare('SELECT GioVao AS start,GioRa AS end FROM PhienChamCongDot WHERE MaPhien=:id ORDER BY GioVao,MaDot');
        $q->execute(['id'=>$sessionId]);return $q->fetchAll(PDO::FETCH_ASSOC)?:[];
    }

    public function findSessionEvidence(int $sessionId,string $type): ?string
    {
        $column=match($type){'in'=>'AnhVao','out'=>'AnhRa',default=>null};if($column===null)return null;
        $q=$this->db()->prepare("SELECT {$column} FROM PhienChamCong WHERE MaPhien=:id");$q->execute(['id'=>$sessionId]);$image=$q->fetchColumn();
        return is_string($image)&&$image!==''?$image:null;
    }

    public function findOwnedSessionEvidence(int $sessionId,int $employeeId,string $type): ?string
    {
        $column=match($type){'in'=>'AnhVao','out'=>'AnhRa',default=>null};if($column===null)return null;
        $q=$this->db()->prepare("SELECT {$column} FROM PhienChamCong WHERE MaPhien=:id AND MaNV=:employee");$q->execute(['id'=>$sessionId,'employee'=>$employeeId]);$image=$q->fetchColumn();
        return is_string($image)&&$image!==''?$image:null;
    }

    public function findOpen(int $employeeId): ?array
    {
        $lock=$this->db()->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':'';
        $q=$this->db()->prepare('SELECT P.* FROM PhienChamCong P JOIN PhienChamCongDot D ON D.MaPhien=P.MaPhien WHERE P.MaNV=:employee AND P.TrangThai=\'OPEN\' AND P.GioRa IS NULL AND D.GioRa IS NULL ORDER BY P.GioVao DESC,P.MaPhien DESC LIMIT 1'.$lock);
        $q->execute(['employee'=>$employeeId]);$r=$q->fetch(PDO::FETCH_ASSOC);return $r===false?null:$r;
    }

    public function lastSession(int $employeeId): ?array
    {
        $q=$this->db()->prepare("SELECT MaPhien,GioVao,GioRa,TrangThai FROM PhienChamCong WHERE MaNV=:employee ORDER BY TaoLuc DESC,MaPhien DESC LIMIT 1");$q->execute(['employee'=>$employeeId]);$r=$q->fetch(PDO::FETCH_ASSOC);return $r===false?null:$r;
    }

    public function create(int $employeeId,int $deviceId,array $schedule,DateTimeImmutable $actualIn,?string $image): int
    {
        $pdo=$this->db();$first=$schedule['assignments'][0];$last=$schedule['assignments'][count($schedule['assignments'])-1];
        $q=$pdo->prepare("INSERT INTO PhienChamCong(MaNV,MaTB,DuKienVao,DuKienRa,GioVao,GioRa,AnhVao,TrangThai) VALUES(:employee,:device,:expected_in,:expected_out,:actual_in,NULL,:image,'OPEN')");
        $q->bindValue(':employee',$employeeId,PDO::PARAM_INT);$q->bindValue(':device',$deviceId,PDO::PARAM_INT);
        $q->bindValue(':expected_in',$schedule['start']->format('Y-m-d H:i:s'));$q->bindValue(':expected_out',$schedule['end']->format('Y-m-d H:i:s'));
        $q->bindValue(':actual_in',$actualIn->format('Y-m-d H:i:s'));$q->bindValue(':image',$image,$image===null?PDO::PARAM_NULL:PDO::PARAM_LOB);$q->execute();
        $id=(int)$pdo->lastInsertId();$link=$pdo->prepare('INSERT INTO PhienChamCongPhanCa(MaPhien,MaPhanCa) VALUES(:session,:assignment)');
        foreach($schedule['assignments'] as $a){$link->execute(['session'=>$id,'assignment'=>$a['assignment_id']]);}
        $dot=$pdo->prepare('INSERT INTO PhienChamCongDot(MaPhien,GioVao,GioRa,AnhVao,AnhRa) VALUES(:session,:in,NULL,:image,NULL)');
        $dot->bindValue(':session',$id,PDO::PARAM_INT);$dot->bindValue(':in',$actualIn->format('Y-m-d H:i:s'));$dot->bindValue(':image',$image,$image===null?PDO::PARAM_NULL:PDO::PARAM_LOB);$dot->execute();
        return $id;
    }

    public function close(int $sessionId,DateTimeImmutable $actualOut,?string $image): bool
    {
        $pdo=$this->db();$suffix=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':'';
        $find=$pdo->prepare('SELECT MaDot FROM PhienChamCongDot WHERE MaPhien=:session AND GioRa IS NULL ORDER BY MaDot DESC LIMIT 1'.$suffix);$find->execute(['session'=>$sessionId]);$dotId=$find->fetchColumn();
        if($dotId===false)return false;
        $dot=$pdo->prepare('UPDATE PhienChamCongDot SET GioRa=:out_at,AnhRa=:image WHERE MaDot=:dot_id AND GioRa IS NULL');
        $dot->bindValue(':out_at',$actualOut->format('Y-m-d H:i:s'));$dot->bindValue(':image',$image,$image===null?PDO::PARAM_NULL:PDO::PARAM_LOB);$dot->bindValue(':dot_id',(int)$dotId,PDO::PARAM_INT);$dot->execute();
        if($dot->rowCount()!==1)return false;
        $q=$pdo->prepare("UPDATE PhienChamCong SET GioRa=:out_at,AnhRa=:image,TrangThai='CLOSED' WHERE MaPhien=:session AND GioRa IS NULL AND TrangThai='OPEN'");
        $q->bindValue(':out_at',$actualOut->format('Y-m-d H:i:s'));$q->bindValue(':image',$image,$image===null?PDO::PARAM_NULL:PDO::PARAM_LOB);$q->bindValue(':session',$sessionId,PDO::PARAM_INT);$q->execute();return $q->rowCount()===1;
    }

    public function markMissingOut(int $sessionId): void
    {
        $q=$this->db()->prepare("UPDATE PhienChamCong SET TrangThai='MISSING_OUT' WHERE MaPhien=:id AND GioRa IS NULL AND TrangThai='OPEN'");$q->execute(['id'=>$sessionId]);
    }

    public function canExtendOpenSessionForShift(int $employeeId,array $shift,string $workDate): bool
    {
        $pdo=$this->db();$lock=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':'';
        $q=$pdo->prepare("SELECT DuKienRa FROM PhienChamCong WHERE MaNV=:employee AND TrangThai='OPEN' AND GioRa IS NULL ORDER BY GioVao DESC,MaPhien DESC LIMIT 1".$lock);$q->execute(['employee'=>$employeeId]);$expected=$q->fetchColumn();
        if($expected===false||$expected===null)return false;
        return $this->shiftFollowsExpectedEnd($shift,$workDate,(string)$expected);
    }

    public function extendOpenSessionForAssignment(int $employeeId,int $assignmentId): bool
    {
        $pdo=$this->db();$lock=$pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql'?' FOR UPDATE':'';
        $q=$pdo->prepare("SELECT P.MaPhien,P.DuKienRa FROM PhienChamCong P WHERE P.MaNV=:employee AND P.TrangThai='OPEN' AND P.GioRa IS NULL ORDER BY P.GioVao DESC,P.MaPhien DESC LIMIT 1".$lock);$q->execute(['employee'=>$employeeId]);$session=$q->fetch(PDO::FETCH_ASSOC);if(!$session)return false;
        $shiftQ=$pdo->prepare('SELECT CLV.GioBatDau,CLV.GioKetThuc,PCN.NgayLamViec FROM PhanCaNhanVien PCN JOIN CaLamViec CLV ON CLV.MaCa=PCN.MaCa WHERE PCN.MaPhanCa=:id');$shiftQ->execute(['id'=>$assignmentId]);$shift=$shiftQ->fetch(PDO::FETCH_ASSOC);if(!$shift)return false;
        if(!$this->shiftFollowsExpectedEnd($shift,(string)$shift['NgayLamViec'],(string)$session['DuKienRa']))return false;
        $timezone=new DateTimeZone('Asia/Ho_Chi_Minh');$end=DateTimeImmutable::createFromFormat('!Y-m-d H:i:s',(string)$shift['NgayLamViec'].' '.substr((string)$shift['GioKetThuc'],0,8),$timezone);
        if(!$end)return false;$start=DateTimeImmutable::createFromFormat('!Y-m-d H:i:s',(string)$shift['NgayLamViec'].' '.substr((string)$shift['GioBatDau'],0,8),$timezone);if($start&&$end<=$start)$end=$end->modify('+1 day');
        $u=$pdo->prepare('UPDATE PhienChamCong SET DuKienRa=:end WHERE MaPhien=:session AND GioRa IS NULL');$u->execute(['end'=>$end->format('Y-m-d H:i:s'),'session'=>(int)$session['MaPhien']]);
        if($pdo->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql')$link=$pdo->prepare('INSERT IGNORE INTO PhienChamCongPhanCa(MaPhien,MaPhanCa) VALUES(:session,:assignment)');else $link=$pdo->prepare('INSERT OR IGNORE INTO PhienChamCongPhanCa(MaPhien,MaPhanCa) VALUES(:session,:assignment)');
        $link->execute(['session'=>(int)$session['MaPhien'],'assignment'=>$assignmentId]);return true;
    }

    private function shiftFollowsExpectedEnd(array $shift,string $workDate,string $expectedEnd): bool
    {
        $timezone=new DateTimeZone('Asia/Ho_Chi_Minh');
        $start=DateTimeImmutable::createFromFormat('!Y-m-d H:i:s',$workDate.' '.substr((string)$shift['GioBatDau'],0,8),$timezone);
        $end=DateTimeImmutable::createFromFormat('!Y-m-d H:i:s',$workDate.' '.substr((string)$shift['GioKetThuc'],0,8),$timezone);
        $planned=DateTimeImmutable::createFromFormat('!Y-m-d H:i:s',$expectedEnd,$timezone);
        if(!$start||!$end||!$planned||$start==$end)return false;if($end<$start)$end=$end->modify('+1 day');
        return $start >= $planned && ($start->getTimestamp()-$planned->getTimestamp()) <= $this->mergeGapMinutes()*60;
    }
}
