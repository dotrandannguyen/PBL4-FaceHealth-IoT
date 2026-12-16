<?php
declare(strict_types=1);
require_once __DIR__ . '/../Model/DAO/ManualAttendanceDAO.php';
require_once __DIR__ . '/AttendanceTimePolicy.php';

final class ManualAttendanceService
{
    private DateTimeZone $zone;

    public function __construct(private PDO $db, private ?Closure $clock = null)
    {
        $this->zone = new DateTimeZone('Asia/Ho_Chi_Minh');
    }

    public static function forApplicationWrites(): self
    {
        Database::assertFineTunedCloneConnection();
        return new self(Database::getConnection());
    }

    public static function available(PDO $db): bool
    {
        return (new ManualAttendanceDAO($db))->hasAuditColumns();
    }

    public static function displayMetadata(array $rows): array
    {
        try {
            $pdo=Database::getConnection();
            if (!self::available($pdo)) return [false,[]];
            $ids=array_values(array_unique(array_filter(array_map(static fn(array $row):int=>(int)($row['MaPhien']??0),$rows))));
            return [true,(new self($pdo))->auditBySession($ids)];
        } catch (Throwable) {
            error_log('Manual attendance metadata read failed.');
            return [false,[]];
        }
    }

    public function auditBySession(array $ids): array
    {
        $audit=[];
        foreach ((new ManualAttendanceDAO($this->db))->auditRows($ids) as $r) {
            foreach (['in'=>'BoSungVao','out'=>'BoSungRa'] as $kind=>$column) {
                if (is_string($r[$column])) $audit[(int)$r['MaPhien']][$kind]=json_decode($r[$column],true);
            }
        }
        return $audit;
    }

    public function add(int $employee, string $plannedStart, ?int $id, string $kind, string $time, string $reason, int $actor, bool $withinTransaction = false): int
    {
        $now = ($this->clock ? ($this->clock)() : new DateTimeImmutable('now',$this->zone))->setTimezone($this->zone);
        $start = DateTimeImmutable::createFromFormat('!Y-m-d H:i:s',$plannedStart,$this->zone);
        $at = DateTimeImmutable::createFromFormat('!Y-m-d\TH:i',$time,$this->zone);
        $reason = trim($reason);
        if ($employee<1 || $actor<1 || !in_array($kind,['in','out'],true)
            || !$start || $start->format('Y-m-d H:i:s')!==$plannedStart
            || !$at || $at->format('Y-m-d\TH:i')!==$time || $at>$now
            || !mb_check_encoding($reason,'UTF-8') || mb_strlen($reason,'UTF-8')<3 || mb_strlen($reason,'UTF-8')>240) {
            throw new DomainException('Nhập đúng giờ thực tế (không ở tương lai) và lý do từ 3 đến 240 ký tự.');
        }
        if (!self::available($this->db)) throw new DomainException('Chưa thể lưu bổ sung chấm công.');
        $repository=new ManualAttendanceDAO($this->db);
        if ($withinTransaction !== $this->db->inTransaction()) throw new LogicException('Invalid attendance transaction ownership.');
        $lock=$repository->isMysql()&&!$withinTransaction?'pbl4_att_'.$employee:null;
        if ($lock!==null) {
            if (!$repository->acquireEmployeeLock($lock)) throw new DomainException('Đang xử lý lượt chấm công khác. Vui lòng thử lại.');
        }
        try {
            if (!$withinTransaction) $this->db->beginTransaction();
            $dao=new WorkSessionDAO($this->db);
            if (!$dao->employeeIsActive($employee)) throw new DomainException('Nhân viên không còn hoạt động.');
            $audit=json_encode(['actor_id'=>$actor,'reason'=>$reason,'recorded_at'=>$now->format('Y-m-d H:i:s')],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
            if ($kind==='in') {
                if ($id!==null) throw new DomainException('Ca này đã có phiên chấm công. Không ghi đè.');
                $rows=$dao->assignments($employee,$start->modify('-2 days')->format('Y-m-d'),$start->modify('+2 days')->format('Y-m-d'));
                $plan=null;
                foreach (WorkSessionPlanner::sessions($rows) as $candidate) {
                    if ($candidate['start']==$start) { $plan=$candidate; break; }
                }
                if ($plan===null) throw new DomainException('Ca đã thay đổi hoặc không còn được phân. Hãy tải lại bảng.');
                if (!$withinTransaction) {
                    require_once __DIR__ . '/LeaveManagementService.php';
                    LeaveManagementService::guardWorkPlan($this->db,$employee,$plan);
                }
                $end=$plan['end'];
                if ($start>$now || $at >= $end || $at < $start->modify('-15 minutes')) {
                    throw new DomainException('Giờ vào phải nằm trong thời gian của ca đã bắt đầu.');
                }
                $keys=array_column($plan['assignments'],'assignment_id');
                $from=$start->modify('-15 minutes')->format('Y-m-d H:i:s');
                $to=$end->format('Y-m-d H:i:s');
                // Check both the plan links and punch time for older, unlinked rows.
                if ($repository->planHasAttendance($employee,$plannedStart,$from,$to,$keys)) throw new DomainException('Ca đã có dữ liệu chấm công. Không ghi đè.');
                if ($repository->hasLegacyCheckIn($employee,$from,$to)) throw new DomainException('Ca đã có lượt trong dữ liệu cũ. Không tạo trùng.');
                if ($end>$now && $dao->findOpen($employee)!==null) throw new DomainException('Nhân viên còn phiên đang mở.');
                $id=$repository->insertCheckIn($employee,$plannedStart,$to,$at->format('Y-m-d H:i:s'),$end<=$now?'MISSING_OUT':'OPEN',$audit,$keys);
            } else {
                if ($id===null) throw new DomainException('Cần có lượt vào trước khi bổ sung lượt ra.');
                $row=$repository->lockOwnedSession($id,$employee);
                if (!$row || $row['DuKienVao']!==$plannedStart || $row['GioVao']===null || $row['DuKienRa']===null
                    || $row['GioRa']!==null || !in_array($row['TrangThai'],['OPEN','MISSING_OUT'],true)) {
                    throw new DomainException('Ca không còn thiếu lượt ra hoặc đã thay đổi. Không ghi đè.');
                }
                $end=new DateTimeImmutable($row['DuKienRa'],$this->zone);
                $in=new DateTimeImmutable($row['GioVao'],$this->zone);
                if ($now<$end || $at<=$in || $at>$end->modify('+12 hours')) {
                    throw new DomainException('Chỉ bổ sung lượt ra sau khi ca kết thúc; giờ ra thực tế phải sau giờ vào và không quá 12 giờ sau ca.');
                }
                $stamp=$at->format('Y-m-d H:i:s');
                if ($repository->hasLaterCheckInBefore($employee,$id,$row['GioVao'],$stamp)) throw new DomainException('Giờ ra bị chồng lên lượt vào của ca khác.');
                if ($repository->closeOpenSegment($id,$stamp)!==1) throw new DomainException('Không tìm thấy đúng một lượt vào cần bổ sung.');
                if ($repository->closeSessionWithAudit($id,$stamp,$audit)!==1) throw new DomainException('Lượt ra đã thay đổi. Không ghi đè.');
            }
            if (!$withinTransaction) $this->db->commit();
            return (int)$id;
        } catch (Throwable $e) {
            if (!$withinTransaction && $this->db->inTransaction()) $this->db->rollBack();
            throw $e;
        } finally {
            if ($lock!==null) {
                try { $repository->releaseEmployeeLock($lock); } catch (PDOException $ignored) {}
            }
        }
    }
}
