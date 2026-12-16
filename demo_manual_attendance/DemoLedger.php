<?php
declare(strict_types=1);
require_once dirname(__DIR__) . '/source/DoAn_ChamCong_AI_Finetuned_Test/Service/WorkSessionReportService.php';
require_once dirname(__DIR__) . '/source/DoAn_ChamCong_AI_Finetuned_Test/Service/MonthlyAttendanceSummary.php';

final class DemoLedger
{
    private const ACTOR = 'Quản trị viên mẫu';
    private DateTimeZone $zone;
    private DateTimeImmutable $now;
    private PDO $pdo;
    public string $day;
    public string $stageDay;

    public function __construct()
    {
        $this->zone = new DateTimeZone('Asia/Ho_Chi_Minh');
        $this->now = new DateTimeImmutable('now', $this->zone);
        $this->day = $this->now->modify('-1 day')->format('Y-m-d');
        $this->stageDay = $this->now->modify('-2 days')->format('Y-m-d');
        $this->pdo = new PDO('sqlite::memory:', null, null, [PDO::ATTR_ERRMODE=>PDO::ERRMODE_EXCEPTION, PDO::ATTR_DEFAULT_FETCH_MODE=>PDO::FETCH_ASSOC]);
        $this->pdo->exec(<<<'SQL'
            PRAGMA foreign_keys=ON;
            CREATE TABLE NhanVien(MaNV INTEGER PRIMARY KEY,HoTen TEXT NOT NULL,DaXoa INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE CaLamViec(MaCa INTEGER PRIMARY KEY,TenCa TEXT,GioBatDau TEXT,GioKetThuc TEXT,LoaiCa TEXT);
            CREATE TABLE PhanCaNhanVien(MaPhanCa INTEGER PRIMARY KEY,MaNV INTEGER,MaCa INTEGER,NgayLamViec TEXT);
            CREATE TABLE PhienChamCong(MaPhien INTEGER PRIMARY KEY,MaNV INTEGER,MaTB INTEGER,DuKienVao TEXT,DuKienRa TEXT,GioVao TEXT,GioRa TEXT,AnhVao BLOB,AnhRa BLOB,TrangThai TEXT);
            CREATE TABLE PhienChamCongDot(MaDot INTEGER PRIMARY KEY,MaPhien INTEGER REFERENCES PhienChamCong,GioVao TEXT NOT NULL,GioRa TEXT);
            CREATE TABLE PhienChamCongPhanCa(MaPhien INTEGER REFERENCES PhienChamCong,MaPhanCa INTEGER REFERENCES PhanCaNhanVien,PRIMARY KEY(MaPhien,MaPhanCa));
            CREATE TABLE DieuChinh(MaPhanCa INTEGER REFERENCES PhanCaNhanVien,Loai TEXT,Gio TEXT,LyDo TEXT,NguoiGhi TEXT,GhiLuc TEXT,PRIMARY KEY(MaPhanCa,Loai));
            INSERT INTO NhanVien VALUES (901,'Nguyễn An (mẫu)',0),(902,'Trần Bình (mẫu)',0),(903,'Lê Chi (mẫu)',0);
            INSERT INTO CaLamViec VALUES (1,'Ca hành chính','08:00:00','17:00:00','THUONG');
        SQL);
        $assign = $this->pdo->prepare('INSERT INTO PhanCaNhanVien VALUES (?, ?, 1, ?)');
        $assign->execute([1,901,$this->day]); $assign->execute([2,902,$this->day]); $assign->execute([3,903,$this->stageDay]);
        $this->create(2,902,$this->day,$this->day.' 08:00:00',$this->day.' 17:00:00');
        $this->create(3,903,$this->stageDay,$this->stageDay.' 08:00:00',null);
    }
    private function create(int $assignment, int $employee, string $date, string $in, ?string $out): void
    {
        $q=$this->pdo->prepare('INSERT INTO PhienChamCong(MaPhien,MaNV,DuKienVao,DuKienRa,GioVao,GioRa,TrangThai) VALUES (?,?,?,?,?,?,?)');
        $q->execute([$assignment,$employee,$date.' 08:00:00',$date.' 17:00:00',$in,$out,$out===null?'MISSING_OUT':'CLOSED']);
        $this->pdo->prepare('INSERT INTO PhienChamCongDot(MaPhien,GioVao,GioRa) VALUES (?,?,?)')->execute([$assignment,$in,$out]);
        $this->pdo->prepare('INSERT INTO PhienChamCongPhanCa VALUES (?,?)')->execute([$assignment,$assignment]);
    }
    /** Replay only corrections captured by this isolated demo. */
    public function apply(array $event): void
    {
        $id = filter_var($event['assignment'] ?? null,FILTER_VALIDATE_INT);
        $kind = $event['kind'] ?? null;
        $time = $event['time'] ?? null;
        $reason = $event['reason'] ?? null;
        if (!in_array($id,[1,2,3],true) || !in_array($kind,['in','out'],true) || !is_string($time) ||
            !is_string($reason) || mb_strlen(trim($reason)) < 3 || mb_strlen(trim($reason)) > 240) {
            throw new DomainException('Chọn lượt và nhập lý do từ 3 đến 240 ký tự.');
        }
        $date = $id===3 ? $this->stageDay : $this->day;
        $at = DateTimeImmutable::createFromFormat('!Y-m-d\TH:i',$time,$this->zone);
        if ($at===false || $at->format('Y-m-d\TH:i')!==$time || $at->format('Y-m-d')!==$date || $at>$this->now) {
            throw new DomainException('Giờ thực tế phải thuộc ngày của ca mẫu.');
        }
        $stamp=$at->format('Y-m-d H:i:s');
        $this->pdo->beginTransaction();
        try {
            $q=$this->pdo->prepare('SELECT GioVao,GioRa FROM PhienChamCong WHERE MaPhien=?');
            $q->execute([$id]); $row=$q->fetch();
            if ($kind==='in') {
                if ($row!==false) throw new DomainException('Ca đã có lượt vào. Không ghi đè.');
                if ($stamp < $date.' 07:45:00' || $stamp >= $date.' 17:00:00') throw new DomainException('Giờ vào phải nằm trong cửa sổ ca mẫu (07:45 đến trước 17:00).');
                $this->create($id, $id===1?901:($id===2?902:903),$date,$stamp,null);
            } else {
                if ($row===false || $row['GioVao']===null) throw new DomainException('Cần bổ sung lượt vào trước.');
                if ($row['GioRa']!==null) throw new DomainException('Ca đã có lượt ra. Không ghi đè.');
                if ($stamp<=$row['GioVao']) throw new DomainException('Giờ ra phải sau giờ vào.');
                $q=$this->pdo->prepare("UPDATE PhienChamCong SET GioRa=?,TrangThai='CLOSED' WHERE MaPhien=? AND GioRa IS NULL");
                $q->execute([$stamp,$id]); if ($q->rowCount()!==1) throw new DomainException('Lượt ra đã thay đổi.');
                $q=$this->pdo->prepare('UPDATE PhienChamCongDot SET GioRa=? WHERE MaPhien=? AND GioRa IS NULL');
                $q->execute([$stamp,$id]); if ($q->rowCount()!==1) throw new LogicException('Session data mismatch');
            }
            $q=$this->pdo->prepare('INSERT INTO DieuChinh VALUES (?,?,?,?,?,?)');
            $q->execute([$id,$kind,$stamp,trim($reason),self::ACTOR,$event['recorded_at'] ?? $this->now->format('Y-m-d H:i:s')]);
            $this->pdo->commit();
        } catch (Throwable $e) {
            if ($this->pdo->inTransaction()) $this->pdo->rollBack();
            throw $e;
        }
    }

    public function read(): array
    {
        $start=substr($this->stageDay,0,7);
        $end=substr($this->day,0,7);
        $from=MonthlyAttendanceSummary::range($start)[0];
        $to=MonthlyAttendanceSummary::range($end)[1];
        $rows=(new WorkSessionReportService($this->pdo,$this->zone))->page($from,$to,null,null,null,25,0)['rows'];
        $audit=[];
        foreach ($this->pdo->query('SELECT * FROM DieuChinh ORDER BY GhiLuc, MaPhanCa, Loai') as $entry) {
            $audit[(int)$entry['MaPhanCa']][$entry['Loai']]=$entry;
        }
        $months=[];
        foreach (array_unique([$start,$end]) as $month) {
            [$first,$last]=MonthlyAttendanceSummary::range($month);
            $months[$month]=['work_days'=>0,'worked_seconds'=>0,'absent'=>0];
            foreach ([901,902,903] as $employee) {
                $employeeRows=array_values(array_filter($rows,static fn(array $row):bool=>$row['MaNV']===$employee));
                $totals=MonthlyAttendanceSummary::build($employeeRows,$first,$last,$this->now);
                foreach ($months[$month] as $key=>$value) $months[$month][$key]+=$totals[$key];
            }
        }
        return [$rows,$audit,$months];
    }
}
