<?php
declare(strict_types=1);

require_once __DIR__ . '/../Database/Database.php';
require_once __DIR__ . '/WorkSessionDAO.php';
require_once __DIR__ . '/../../Service/WorkSessionReportService.php';

final class MyDAO
{
    public function __construct(private ?PDO $connection=null){}
    private function pdo():PDO{return $this->connection??Database::getConnection();}

    /** Đọc hồ sơ chỉ theo MaNV đã lấy từ session ở tầng Controller. */
    public function findProfile(int $employeeId): ?array
    {
        $statement = $this->pdo()->prepare(<<<'SQL'
            SELECT NV.MaNV, NV.HoTen, NV.MaVaiTro, VT.TenVaiTro
            FROM NhanVien NV
            LEFT JOIN VaiTro VT ON VT.MaVaiTro = NV.MaVaiTro
            WHERE NV.MaNV = :employee_id
            LIMIT 1
            SQL);
        $statement->execute(['employee_id' => $employeeId]);
        $profile = $statement->fetch();

        return $profile === false ? null : $profile;
    }

    /** Lấy ca và chấm công của chính nhân viên trong session cho ngày hiện tại. */
    public function findToday(int $employeeId, string $date): array
    {
        $pdo=$this->pdo();
        if(WorkSessionDAO::schemaAvailable($pdo)){
            $result=(new WorkSessionReportService($pdo))->page($date,$date,$employeeId,null,null,100,0,true);$sessions=$result['rows'];$shift=null;$attendance=null;
            // The headline shift, status and evidence must all refer to the same session.
            $ordered=$sessions;
            usort($ordered,static function(array $a,array $b):int{
                $rank=static fn(array $r):int => $r['GioVao']===null?2:($r['GioRa']===null&&!$r['IsAnomaly']?0:1);
                $priority=$rank($a)<=>$rank($b);
                if($priority!==0)return $priority;
                return $rank($a)===2?strcmp($a['DuKienVao'],$b['DuKienVao']):strcmp($b['GioVao'],$a['GioVao']);
            });
            $row=$ordered[0]??null;
            if($row!==null){
                $shift=['TenCa'=>$row['TenCa'],'GioBatDau'=>$row['GioBatDau'],'GioKetThuc'=>$row['GioKetThuc'],'Timeline'=>$row['Timeline'],'TrangThaiChung'=>$row['TrangThaiChung']];
                if($row['GioVao']!==null||$row['GioRa']!==null)$attendance=['MaCC'=>$row['MaCC'],'EvidenceSource'=>'session','GioVao'=>$row['GioVao'],'GioRa'=>$row['GioRa'],'HasImageIn'=>$row['HasImageIn'],'HasImageOut'=>$row['HasImageOut'],'TrangThaiVao'=>$row['TrangThaiVao'],'TrangThaiRa'=>$row['TrangThaiRa']];
            }
            return ['shift'=>$shift,'attendance'=>$attendance,'sessions'=>$sessions,'summary'=>$result['summary']];
        }
        $statement = $this->pdo()->prepare(<<<'SQL'
            SELECT CLV.MaCa, CLV.TenCa, CLV.GioBatDau, CLV.GioKetThuc
            FROM PhanCaNhanVien PCN
            INNER JOIN CaLamViec CLV ON CLV.MaCa = PCN.MaCa
            WHERE PCN.MaNV = :employee_id AND PCN.NgayLamViec = :work_date
            LIMIT 1
            SQL);
        $statement->execute(['employee_id' => $employeeId, 'work_date' => $date]);
        $shift = $statement->fetch();

        $start = $date . ' 00:00:00';
        $end = (new DateTimeImmutable($date))->modify('+1 day')->format('Y-m-d') . ' 00:00:00';
        $statement = $this->pdo()->prepare(<<<'SQL'
            SELECT
                MaCC, GioVao, GioRa,
                CASE WHEN COALESCE(OCTET_LENGTH(AnhVao), 0) > 0 THEN 1 ELSE 0 END AS HasImageIn,
                CASE WHEN COALESCE(OCTET_LENGTH(AnhRa), 0) > 0 THEN 1 ELSE 0 END AS HasImageOut
            FROM ChamCong
            WHERE MaNV = :employee_id AND GioVao >= :day_start AND GioVao < :day_end
            ORDER BY GioVao ASC, MaCC ASC
            LIMIT 1
            SQL);
        $statement->execute([
            'employee_id' => $employeeId,
            'day_start' => $start,
            'day_end' => $end,
        ]);
        $attendance = $statement->fetch();

        return [
            'shift' => $shift === false ? null : $shift,
            'attendance' => $attendance === false ? null : $attendance,
        ];
    }

    public function countAttendanceHistory(int $employeeId, string $fromDate, string $toDate): int
    {
        $pdo = $this->pdo();
        if(WorkSessionDAO::schemaAvailable($pdo)){
            [$fromDate,$toDate]=$this->sessionHistoryDates($fromDate,$toDate);
            return (new WorkSessionReportService($pdo))->page($fromDate,$toDate,$employeeId,null,null,1,0)['total'];
        }
        if ($fromDate === '' && $toDate === '') {
            $statement = $pdo->prepare(<<<'SQL'
                SELECT COUNT(*) FROM (
                    SELECT MaCC FROM ChamCong
                    WHERE MaNV = :employee_id
                    ORDER BY GioVao DESC, MaCC DESC
                    LIMIT 30
                ) RecentAttendance
                SQL);
            $statement->execute(['employee_id' => $employeeId]);
        } else {
            [$where, $params] = $this->historyFilters($employeeId, $fromDate, $toDate);
            $statement = $pdo->prepare('SELECT COUNT(*) FROM ChamCong CC WHERE ' . $where);
            $statement->execute($params);
        }

        return (int)$statement->fetchColumn();
    }

    /** Truy vấn lịch sử chấm công của một MaNV, lọc ngày và phân trang. */
    public function findAttendanceHistory(
        int $employeeId,
        string $fromDate,
        string $toDate,
        int $limit,
        int $offset
    ): array {
        $pdo=$this->pdo();
        if(WorkSessionDAO::schemaAvailable($pdo)){
            [$fromDate,$toDate]=$this->sessionHistoryDates($fromDate,$toDate);
            $result=(new WorkSessionReportService($pdo))->page($fromDate,$toDate,$employeeId,null,null,$limit,$offset);
            return array_map(static function(array $row):array{
                $row['MaCC']=$row['MaPhien'];$row['TenCa']=$row['TenCa'];$row['Statuses']=['entry'=>$row['TrangThaiVao'],'exit'=>$row['TrangThaiRa'],'overall'=>$row['TrangThaiChung']];return $row;
            },$result['rows']);
        }
        if ($fromDate === '' && $toDate === '') {
            $where = 'CC.MaNV = :employee_id';
            $params = ['employee_id' => $employeeId];
            $recentLimit = 'LIMIT 30';
        } else {
            [$where, $params] = $this->historyFilters($employeeId, $fromDate, $toDate);
            $recentLimit = '';
        }

        $statement = $this->pdo()->prepare(<<<SQL
            SELECT
                CC.MaCC, CC.MaNV, CC.GioVao, CC.GioRa,
                CLV.TenCa, CLV.GioBatDau, CLV.GioKetThuc,
                CC.HasImageIn, CC.HasImageOut
            FROM (
                SELECT
                    CC.MaCC, CC.MaNV, CC.MaCa, CC.GioVao, CC.GioRa,
                    CASE WHEN COALESCE(OCTET_LENGTH(CC.AnhVao), 0) > 0 THEN 1 ELSE 0 END AS HasImageIn,
                    CASE WHEN COALESCE(OCTET_LENGTH(CC.AnhRa), 0) > 0 THEN 1 ELSE 0 END AS HasImageOut
                FROM ChamCong CC
                WHERE {$where}
                ORDER BY CC.GioVao DESC, CC.MaCC DESC
                {$recentLimit}
            ) CC
            LEFT JOIN CaLamViec CLV ON CLV.MaCa = CC.MaCa
            ORDER BY CC.GioVao DESC, CC.MaCC DESC
            LIMIT :limit OFFSET :offset
            SQL);
        foreach ($params as $name => $value) {
            $statement->bindValue(':' . $name, $value, is_int($value) ? PDO::PARAM_INT : PDO::PARAM_STR);
        }
        $statement->bindValue(':limit', $limit, PDO::PARAM_INT);
        $statement->bindValue(':offset', $offset, PDO::PARAM_INT);
        $statement->execute();

        return $statement->fetchAll();
    }

    /** Lấy lịch sử sức khỏe thuộc riêng một nhân viên. */
    public function findHealth(int $employeeId): array
    {
        $statement = $this->pdo()->prepare(<<<'SQL'
            SELECT SK.NhipTim, SK.SpO2, SK.ThoiGian,
                   (
                       SELECT TT.MaBieuHien
                       FROM LichSuTrangThai TT
                       WHERE TT.MaNV = SK.MaNV
                         AND ABS(TIMESTAMPDIFF(SECOND, TT.ThoiGian, SK.ThoiGian)) <= 90
                       ORDER BY ABS(TIMESTAMPDIFF(SECOND, TT.ThoiGian, SK.ThoiGian)) ASC, TT.MaTT DESC
                       LIMIT 1
                   ) AS MaBieuHien
            FROM LichSuSucKhoe SK
            WHERE SK.MaNV = :employee_id
            ORDER BY SK.ThoiGian DESC, SK.MaSK DESC
            LIMIT 30
            SQL);
        $statement->execute(['employee_id' => $employeeId]);

        return $statement->fetchAll();
    }

    /** Trả ảnh bằng chứng chỉ khi MaCC thuộc đúng MaNV đã xác thực. */
    public function findOwnedEvidence(int $attendanceId, int $employeeId, string $type, bool $sessionLedger=false): ?string
    {
        if($sessionLedger)return (new WorkSessionDAO($this->pdo()))->findOwnedSessionEvidence($attendanceId,$employeeId,$type);
        $column = match ($type) {
            'in' => 'AnhVao',
            'out' => 'AnhRa',
            default => null,
        };
        if ($column === null) {
            return null;
        }

        $statement = $this->pdo()->prepare(
            "SELECT {$column} FROM ChamCong WHERE MaCC = :attendance_id AND MaNV = :employee_id LIMIT 1"
        );
        $statement->execute(['attendance_id' => $attendanceId, 'employee_id' => $employeeId]);
        $image = $statement->fetchColumn();

        return is_string($image) && $image !== '' ? $image : null;
    }

    private function sessionHistoryDates(string $fromDate,string $toDate):array
    {
        $timezone=new DateTimeZone('Asia/Ho_Chi_Minh');$today=new DateTimeImmutable('now',$timezone);
        if($fromDate===''&&$toDate==='')return [$today->modify('-29 days')->format('Y-m-d'),$today->format('Y-m-d')];
        if($fromDate==='')$fromDate=(new DateTimeImmutable($toDate,$timezone))->modify('-29 days')->format('Y-m-d');
        if($toDate==='')$toDate=$today->format('Y-m-d');
        return [$fromDate,$toDate];
    }

    private function historyFilters(int $employeeId, string $fromDate, string $toDate): array
    {
        $where = ['CC.MaNV = :employee_id'];
        $params = ['employee_id' => $employeeId];
        if ($fromDate !== '') {
            $where[] = 'CC.GioVao >= :from_date';
            $params['from_date'] = $fromDate . ' 00:00:00';
        }
        if ($toDate !== '') {
            $where[] = 'CC.GioVao < DATE_ADD(:to_date, INTERVAL 1 DAY)';
            $params['to_date'] = $toDate . ' 00:00:00';
        }

        return [implode(' AND ', $where), $params];
    }
}

