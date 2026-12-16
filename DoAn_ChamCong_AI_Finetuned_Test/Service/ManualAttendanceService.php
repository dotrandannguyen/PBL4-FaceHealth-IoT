<?php
declare(strict_types=1);
require_once __DIR__ . '/../Model/DAO/WorkSessionDAO.php';
require_once __DIR__ . '/AttendanceTimePolicy.php';

final class ManualAttendanceService
{
    private DateTimeZone $zone;

    public function __construct(private PDO $db, private ?Closure $clock = null)
    {
        $this->zone = new DateTimeZone('Asia/Ho_Chi_Minh');
    }

    public static function available(PDO $db): bool
    {
        if (!WorkSessionDAO::schemaAvailable($db)) return false;
        if ($db->getAttribute(PDO::ATTR_DRIVER_NAME) === 'sqlite') {
            $names=array_column($db->query('PRAGMA table_info(PhienChamCong)')->fetchAll(PDO::FETCH_ASSOC),'name');
            return in_array('BoSungVao',$names,true) && in_array('BoSungRa',$names,true);
        }
        return (int)$db->query("SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND LOWER(TABLE_NAME)='phienchamcong' AND COLUMN_NAME IN ('BoSungVao','BoSungRa')")->fetchColumn() === 2;
    }

    public function add(int $employee, string $plannedStart, ?int $id, string $kind, string $time, string $reason, int $actor): void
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
        $mysql=$this->db->getAttribute(PDO::ATTR_DRIVER_NAME)==='mysql';
        $lock=$mysql?'pbl4_att_'.$employee:null;
        if ($lock!==null) {
            $q=$this->db->prepare('SELECT GET_LOCK(?,5)');
            $q->execute([$lock]);
            if ((int)$q->fetchColumn()!==1) throw new DomainException('Đang xử lý lượt chấm công khác. Vui lòng thử lại.');
        }
        try {
            $this->db->beginTransaction();
            $dao=new WorkSessionDAO($this->db);
            if (!$dao->employeeIsActive($employee)) throw new DomainException('Nhân viên không còn hoạt động.');
            $audit=json_encode(['actor_id'=>$actor,'reason'=>$reason,'recorded_at'=>$now->format('Y-m-d H:i:s')],JSON_UNESCAPED_UNICODE|JSON_THROW_ON_ERROR);
            $suffix=$mysql?' FOR UPDATE':'';
            if ($kind==='in') {
                if ($id!==null) throw new DomainException('Ca này đã có phiên chấm công. Không ghi đè.');
                $rows=$dao->assignments($employee,$start->modify('-2 days')->format('Y-m-d'),$start->modify('+2 days')->format('Y-m-d'));
                $plan=null;
                foreach (WorkSessionPlanner::sessions($rows) as $candidate) {
                    if ($candidate['start']==$start) { $plan=$candidate; break; }
                }
                if ($plan===null) throw new DomainException('Ca đã thay đổi hoặc không còn được phân. Hãy tải lại bảng.');
                $end=$plan['end'];
                if ($start>$now || $at >= $end || $at < $start->modify('-15 minutes')) {
                    throw new DomainException('Giờ vào phải nằm trong thời gian của ca đã bắt đầu.');
                }
                $keys=array_column($plan['assignments'],'assignment_id');
                $slots=implode(',',array_fill(0,count($keys),'?'));
                $from=$start->modify('-15 minutes')->format('Y-m-d H:i:s');
                $to=$end->format('Y-m-d H:i:s');
                // Check both the plan links and punch time for older, unlinked rows.
                $q=$this->db->prepare("SELECT P.MaPhien FROM PhienChamCong P WHERE P.MaNV=? AND
                    (P.DuKienVao=? OR (P.GioVao<? AND P.GioVao>=?)
                     OR (P.GioVao<? AND P.GioRa>?) OR EXISTS(SELECT 1 FROM PhienChamCongPhanCa L WHERE L.MaPhien=P.MaPhien AND L.MaPhanCa IN ($slots)))
                     LIMIT 1".$suffix);
                $q->execute([$employee,$plannedStart,$to,$from,$to,$from,...$keys]);
                if ($q->fetchColumn()!==false) throw new DomainException('Ca đã có dữ liệu chấm công. Không ghi đè.');
                $q=$this->db->prepare('SELECT MaCC FROM ChamCong WHERE MaNV=? AND GioVao>=? AND GioVao<? LIMIT 1'.$suffix);
                $q->execute([$employee,$from,$to]);
                if ($q->fetchColumn()!==false) throw new DomainException('Ca đã có lượt trong dữ liệu cũ. Không tạo trùng.');
                if ($end>$now && $dao->findOpen($employee)!==null) throw new DomainException('Nhân viên còn phiên đang mở.');
                $q=$this->db->prepare('INSERT INTO PhienChamCong (MaNV,DuKienVao,DuKienRa,GioVao,TrangThai,BoSungVao) VALUES (?,?,?,?,?,?)');
                $q->execute([$employee,$plannedStart,$to,$at->format('Y-m-d H:i:s'),$end<=$now?'MISSING_OUT':'OPEN',$audit]);
                $id=(int)$this->db->lastInsertId();
                $link=$this->db->prepare('INSERT INTO PhienChamCongPhanCa (MaPhien,MaPhanCa) VALUES (?,?)');
                foreach ($keys as $key) $link->execute([$id,$key]);
                $this->db->prepare('INSERT INTO PhienChamCongDot (MaPhien,GioVao) VALUES (?,?)')->execute([$id,$at->format('Y-m-d H:i:s')]);
            } else {
                if ($id===null) throw new DomainException('Cần có lượt vào trước khi bổ sung lượt ra.');
                $q=$this->db->prepare('SELECT DuKienVao,DuKienRa,GioVao,GioRa,TrangThai FROM PhienChamCong WHERE MaPhien=? AND MaNV=?'.$suffix);
                $q->execute([$id,$employee]); $row=$q->fetch(PDO::FETCH_ASSOC);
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
                $q=$this->db->prepare('SELECT MaPhien FROM PhienChamCong WHERE MaNV=? AND MaPhien<>? AND GioVao>? AND GioVao<? LIMIT 1'.$suffix);
                $q->execute([$employee,$id,$row['GioVao'],$stamp]);
                if ($q->fetchColumn()!==false) throw new DomainException('Giờ ra bị chồng lên lượt vào của ca khác.');
                $q=$this->db->prepare('UPDATE PhienChamCongDot SET GioRa=? WHERE MaPhien=? AND GioRa IS NULL AND GioVao<?');
                $q->execute([$stamp,$id,$stamp]);
                if ($q->rowCount()!==1) throw new DomainException('Không tìm thấy đúng một lượt vào cần bổ sung.');
                $q=$this->db->prepare("UPDATE PhienChamCong SET GioRa=?,TrangThai='CLOSED',BoSungRa=? WHERE MaPhien=? AND GioRa IS NULL AND BoSungRa IS NULL");
                $q->execute([$stamp,$audit,$id]);
                if ($q->rowCount()!==1) throw new DomainException('Lượt ra đã thay đổi. Không ghi đè.');
            }
            $this->db->commit();
        } catch (Throwable $e) {
            if ($this->db->inTransaction()) $this->db->rollBack();
            throw $e;
        } finally {
            if ($lock!==null) {
                try { $this->db->prepare('SELECT RELEASE_LOCK(?)')->execute([$lock]); } catch (PDOException $ignored) {}
            }
        }
    }
}
