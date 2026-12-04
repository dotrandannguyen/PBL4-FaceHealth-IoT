<?php
declare(strict_types=1);

require_once __DIR__ . '/../Database/Database.php';
require_once __DIR__ . '/../AttendanceModel.php';
require_once __DIR__ . '/../../Service/AttendanceTimePolicy.php';
require_once __DIR__ . '/WorkSessionDAO.php';
require_once __DIR__ . '/../../Service/WorkSessionReportService.php';

final class DashboardDAO
{
    public function __construct(private ?PDO $connection=null){}

    /** Đọc các KPI, chấm công và hoạt động tuần cho ngày đã chọn. */
    public function findOverview(string $date): array
    {
        $pdo = $this->connection ?? Database::getConnection();
        if(WorkSessionDAO::schemaAvailable($pdo))return $this->findWorkSessionOverview($pdo,$date);
        $activeEmployee = Database::activeEmployeePredicate('', $pdo);
        $activeEmployeeNv = Database::activeEmployeePredicate('nv', $pdo);
        $attendanceRows = (new AttendanceModel())->findDaily($date);
        $summary = [
            'assigned_today' => 0,
            'on_time' => 0,
            'late' => 0,
            'early' => 0,
            'missing_due' => 0,
        ];
        $timezone = new DateTimeZone('Asia/Ho_Chi_Minh');
        $now = new DateTimeImmutable('now', $timezone);
        $selectedDate = new DateTimeImmutable($date, $timezone);
        $today = $now->format('Y-m-d');
        $earlyMinutes = max(0, min(180, (int)(getenv('ATTENDANCE_EARLY_CHECKIN_MINUTES') ?: 15)));
        $latestMinutes = max(1, min(720, (int)(getenv('ATTENDANCE_LATEST_CHECKIN_MINUTES_AFTER_START') ?: 720)));

        foreach ($attendanceRows as &$row) {
            $hasShift = $row['TenCa'] !== null;
            $clockIn = $this->formatClock($row['GioVao'] ?? null);
            $clockOut = $this->formatClock($row['GioRa'] ?? null);
            $shiftStart = $this->formatTime($row['GioBatDau'] ?? null);
            $shiftEnd = $this->formatTime($row['GioKetThuc'] ?? null);
            $statusIn = '--';
            $statusOut = '--';

            if ($hasShift) {
                $summary['assigned_today']++;
                if ($clockIn === null) {
                    $startAt = $shiftStart === null ? null : new DateTimeImmutable($date . ' ' . $shiftStart, $timezone);
                    $isDue = $date < $today || ($date === $today && $startAt !== null && $now >= $startAt);
                    $statusIn = $isDue ? 'Thiếu check-in' : 'Chưa đến giờ';
                    if ($isDue) $summary['missing_due']++;
                } else {
                    $classified = AttendanceTimePolicy::classify(
                        $shiftStart, $shiftEnd, $row['GioVao'] ?? null, $row['GioRa'] ?? null,
                        $earlyMinutes, $latestMinutes
                    );
                    $statusIn = $classified['entry'];
                    $statusOut = $classified['exit'];
                    if ($statusIn === 'Đúng giờ') $summary['on_time']++;
                    elseif (str_starts_with($statusIn, 'Đi trễ')) $summary['late']++;
                    if (str_starts_with($statusOut, 'Về sớm')) $summary['early']++;
                }
            } elseif ($clockIn !== null) {
                $statusIn = 'Bất thường';
                $statusOut = $clockOut === null ? '--' : 'Bất thường';
            } else {
                $statusIn = 'Chưa phân ca';
            }

            $row['GioVaoDisplay'] = $clockIn ?? '--';
            $row['GioRaDisplay'] = $clockOut ?? '--';
            $row['TenCaDisplay'] = $row['TenCa'] ?? 'Chưa phân ca';
            $row['ThoiGianCa'] = $shiftStart !== null && $shiftEnd !== null
                ? $shiftStart . '–' . $shiftEnd
                : '--';
            $row['TrangThaiVao'] = $statusIn;
            $row['TrangThaiRa'] = $statusOut;
        }
        unset($row);

        $endOfDay = (new DateTimeImmutable($date, new DateTimeZone('Asia/Ho_Chi_Minh')))
            ->modify('+1 day')
            ->format('Y-m-d') . ' 00:00:00';

        $weekStart = (new DateTimeImmutable($date, new DateTimeZone('Asia/Ho_Chi_Minh')))
            ->modify('-6 days')
            ->format('Y-m-d');
        $weeklyStatement = $pdo->prepare(<<<SQL
            SELECT
                DATE(CC.GioVao) AS Ngay,
                COUNT(CC.MaCC) AS SoNguoiVao,
                SUM(CASE WHEN CC.GioRa IS NOT NULL THEN 1 ELSE 0 END) AS SoNguoiRa
            FROM ChamCong CC
            INNER JOIN NhanVien NV ON NV.MaNV = CC.MaNV AND {$activeEmployeeNv}
            WHERE CC.GioVao >= :week_start AND CC.GioVao < :day_after
            GROUP BY DATE(CC.GioVao)
            ORDER BY Ngay ASC
            SQL);
        $weeklyStatement->execute([
            'week_start' => $weekStart . ' 00:00:00',
            'day_after' => $endOfDay,
        ]);
        $weeklyByDate = [];
        foreach ($weeklyStatement->fetchAll() as $weeklyRow) {
            $weeklyByDate[(string)$weeklyRow['Ngay']] = [
                'check_in' => (int)$weeklyRow['SoNguoiVao'],
                'check_out' => (int)$weeklyRow['SoNguoiRa'],
            ];
        }
        $weekly = [];
        $weekStartDate = new DateTimeImmutable($weekStart, new DateTimeZone('Asia/Ho_Chi_Minh'));
        for ($offset = 0; $offset < 7; $offset++) {
            $day = $weekStartDate->modify('+' . $offset . ' days');
            $dayKey = $day->format('Y-m-d');
            $weekly[] = [
                'date' => $dayKey,
                'label' => ['CN', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7'][(int)$day->format('w')],
                'check_in' => $weeklyByDate[$dayKey]['check_in'] ?? 0,
                'check_out' => $weeklyByDate[$dayKey]['check_out'] ?? 0,
            ];
        }

        return [
            'date' => $date,
            'summary' => $summary,
            'attendance' => $attendanceRows,
            'weekly' => $weekly,
        ];
    }

    private function findWorkSessionOverview(PDO $pdo,string $date):array
    {
        $report=(new WorkSessionReportService($pdo))->page($date,$date,null,null,null,10000,0);
        $rows=$report['rows'];$known=[];
        foreach($rows as &$row){
            $known[(int)$row['MaNV']]=true;
            $row['GioVaoDisplay']=$this->formatClock($row['GioVao']??null)??'--';$row['GioRaDisplay']=$this->formatClock($row['GioRa']??null)??'--';
            $row['TenCaDisplay']=$row['TenCa']!==''?$row['TenCa']:'Chưa phân ca';
            $row['ThoiGianCa']=implode(' · ',array_map(static fn($t)=>$t['start']->format('H:i').'–'.$t['end']->format('H:i'),$row['Timeline']??[]));
        }unset($row);
        $active=Database::activeEmployeePredicate('NV',$pdo);$employees=$pdo->query('SELECT NV.MaNV,NV.HoTen FROM NhanVien NV WHERE '.$active.' ORDER BY NV.MaNV')->fetchAll(PDO::FETCH_ASSOC);
        foreach($employees as $employee){$id=(int)$employee['MaNV'];if(isset($known[$id]))continue;$rows[]=['MaNV'=>$id,'HoTen'=>(string)$employee['HoTen'],'TenCaDisplay'=>'Chưa phân ca','ThoiGianCa'=>'--','GioVaoDisplay'=>'--','GioRaDisplay'=>'--','TrangThaiVao'=>'Chưa phân ca','TrangThaiRa'=>'--','Timeline'=>[]];}

        $timezone=new DateTimeZone('Asia/Ho_Chi_Minh');$weekStart=(new DateTimeImmutable($date,$timezone))->modify('-6 days')->format('Y-m-d');$afterDay=(new DateTimeImmutable($date,$timezone))->modify('+1 day')->format('Y-m-d');
        $activeNv=Database::activeEmployeePredicate('NV',$pdo);
        $weeklyQuery=$pdo->prepare("SELECT Events.Ngay,SUM(CASE WHEN Events.PunchType='IN' THEN 1 ELSE 0 END) AS SoNguoiVao,SUM(CASE WHEN Events.PunchType='OUT' THEN 1 ELSE 0 END) AS SoNguoiRa FROM (
            SELECT DATE(P.GioVao) AS Ngay,P.MaNV,'IN' AS PunchType FROM PhienChamCong P JOIN NhanVien NV ON NV.MaNV=P.MaNV WHERE P.GioVao>=:from_in AND P.GioVao<:to_in AND {$activeNv}
            UNION ALL
            SELECT DATE(P.GioRa) AS Ngay,P.MaNV,'OUT' AS PunchType FROM PhienChamCong P JOIN NhanVien NV ON NV.MaNV=P.MaNV WHERE P.GioRa>=:from_out AND P.GioRa<:to_out AND {$activeNv}
        ) Events GROUP BY Events.Ngay ORDER BY Events.Ngay");
        $weeklyQuery->execute(['from_in'=>$weekStart.' 00:00:00','to_in'=>$afterDay.' 00:00:00','from_out'=>$weekStart.' 00:00:00','to_out'=>$afterDay.' 00:00:00']);
        $byDate=[];foreach($weeklyQuery->fetchAll(PDO::FETCH_ASSOC) as $item)$byDate[(string)$item['Ngay']]=['check_in'=>(int)$item['SoNguoiVao'],'check_out'=>(int)$item['SoNguoiRa']];
        $weekly=[];$start=new DateTimeImmutable($weekStart,$timezone);for($i=0;$i<7;$i++){$day=$start->modify('+'.$i.' days');$key=$day->format('Y-m-d');$weekly[]=['date'=>$key,'label'=>['CN','T2','T3','T4','T5','T6','T7'][(int)$day->format('w')],'check_in'=>$byDate[$key]['check_in']??0,'check_out'=>$byDate[$key]['check_out']??0];}
        $summary=['assigned_today'=>$report['summary']['assigned_people'],'on_time'=>$report['summary']['on_time'],'late'=>$report['summary']['late'],'early'=>$report['summary']['early'],'missing_due'=>$report['summary']['missing_due']];
        return ['date'=>$date,'summary'=>$summary,'attendance'=>$rows,'weekly'=>$weekly];
    }

    private function formatClock(mixed $value): ?string
    {
        if ($value === null || $value === '') {
            return null;
        }

        return (new DateTimeImmutable((string)$value))->format('H:i:s');
    }

    private function formatTime(mixed $value): ?string
    {
        if ($value === null || $value === '') {
            return null;
        }

        return substr((string)$value, 0, 8);
    }
}

