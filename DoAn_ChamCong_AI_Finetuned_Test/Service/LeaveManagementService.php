<?php
declare(strict_types=1);
require_once __DIR__.'/LeaveRules.php';
require_once __DIR__.'/ManualAttendanceService.php';
require_once __DIR__.'/../Model/DAO/LeaveManagementDAO.php';

final class LeaveManagementService {
    private LeaveManagementDAO $dao;

    public function __construct(private PDO $db,private ?Closure $clock=null) {
        $this->dao = new LeaveManagementDAO($db);
    }
    private function now(): DateTimeImmutable {
        $tz=new DateTimeZone('Asia/Ho_Chi_Minh');
        return ($this->clock ? ($this->clock)() : new DateTimeImmutable('now',$tz))->setTimezone($tz);
    }
    private function lock(string $key): void {
        if (!$this->dao->acquireLock($key)) {
            throw new DomainException('Đang có thao tác liên quan. Vui lòng thử lại.');
        }
    }
    public static function forApplication(bool $write = false): self {
        if ($write) Database::assertFineTunedCloneConnection();
        return new self(Database::getConnection());
    }
    public function isInstalled(): bool { return $this->dao->available(); }
    public static function applicationExclusions(string $from,string $to,?int $employeeId=null): array {
        return self::exclusions(Database::getConnection(),$from,$to,$employeeId);
    }
    public static function available(PDO $db): bool {
        return (new LeaveManagementDAO($db))->available();
    }
    public static function exclusions(PDO $db,string $from,string $to,?int $employeeId=null): array {
        $out=['holidays'=>[],'leave'=>[]];
        $dao=new LeaveManagementDAO($db);
        if (!$dao->available()) return $out;
        foreach ($dao->holidays($from,$to) as $r) $out['holidays'][$r['Ngay']]=$r['Ten'];
        foreach ($dao->approvedLeave($from,$to,$employeeId) as $r) foreach ((json_decode($r['DuLieu'],true,512,JSON_THROW_ON_ERROR)['days']??[]) as $date) {
            if ($date>=$from && $date<=$to) $out['leave'][(int)$r['MaNV']][$date]=true;
        }
        return $out;
    }
    public static function balance(array $s,int $emp,int $year): array { return LeaveRules::balance($s,$emp,$year); }
    private function load(string $role,int $emp,int $year,?int $target=null,?string $holidayDate=null,bool $loadPlans=true): array {
        if (!in_array($role,['admin','employee'],true) || ($role==='employee'&&$emp<1) || $year<2000 || $year>2099) throw new DomainException('Vai trò hoặc năm không hợp lệ.');
        if (!self::available($this->db)) throw new DomainException('Cơ sở dữ liệu chưa cài đặt chức năng nghỉ phép.');
        $from=$year.'-01-01'; $to=$year.'-12-31';
        $s=['employees'=>[],'people'=>[],'holidays'=>[],'requests'=>[],'shifts'=>[],'correctionOptions'=>[],'quotas'=>[],'leave_policies'=>[],'nextId'=>1];
        $scope=$role==='employee'?$emp:null;
        foreach ($this->dao->employees($scope) as $p) $s['people'][(int)$p['MaNV']]=$s['employees'][(int)$p['MaNV']]=(string)$p['HoTen'];
        if ($role==='employee'&&!isset($s['employees'][$emp])) throw new DomainException('Nhân viên không còn hoạt động.');
        foreach ($this->dao->holidays($from,$to) as $r) $s['holidays'][$r['Ngay']]=['name'=>$r['Ten']];
        foreach ($this->dao->annualPolicies($year,$scope) as $r) $s['leave_policies'][$year][(int)$r['MaNV']]=json_decode($r['ChinhSach'],true,512,JSON_THROW_ON_ERROR);
        // The current year's demo policy grants every active employee the
        // full allowance on registration. Historical policies stay untouched.
        $today = $this->now()->format('Y-m-d');
        if ($year === (int)substr($today, 0, 4)) {
            $allowance = AnnualLeavePolicy::STANDARD_BASE_DAYS;
            foreach (array_keys($s['employees']) as $id) {
                $s['leave_policies'][$year][$id] = [
                    'base_days'=>$allowance, 'quota'=>$allowance, 'quota_twelfths'=>$allowance*12,
                ];
            }
        }
        foreach ($this->dao->requests($from,$to,$scope) as $r) {
            if (!isset($s['employees'][(int)$r['MaNV']])) continue;
            $s['requests'][]=['id'=>(int)$r['MaYeuCau'],'emp'=>(int)$r['MaNV'],'type'=>$r['Loai'],'status'=>$r['TrangThai'],'from'=>$r['TuNgay'],'to'=>$r['DenNgay']]+json_decode($r['DuLieu'],true,512,JSON_THROW_ON_ERROR);
            $s['nextId']=max($s['nextId'],(int)$r['MaYeuCau']+1);
        }
        if ($role==='employee') $target=$emp;
        if ($loadPlans && $target!==null) $s['shifts']=$this->plans($target,$from,$to);
        if ($holidayDate!==null) foreach ($s['requests'] as $r) {
            if ($r['type']==='leave' && $r['status']==='approved' && $r['from']<=$holidayDate && $r['to']>=$holidayDate) {
                foreach ($this->plans($r['emp'],$holidayDate,$holidayDate) as $plan) $s['shifts'][]=$plan;
            }
        }
        if ($loadPlans && $role==='employee') {
            $now=$this->now()->format('Y-m-d H:i');
            $blocked=self::exclusions($this->db,($year-1).'-12-30',($year+1).'-01-03',$emp);
            $s['correctionOptions']=array_values(array_filter($s['shifts'],static fn($shift) =>
                str_starts_with($shift['date'],(string)$year.'-') && $shift['end_at']<=$now
                && ($shift['in']===''||$shift['out']==='') && ($shift['in']===''||$shift['session_id']!==null)
                && self::correctable($shift,$blocked)));
        }
        return $s;
    }
    public function state(string $role,int $emp,int $year): array { return $this->load($role,$emp,$year); }
    private function plans(int $emp,string $from,string $to): array {
        $dao=new WorkSessionDAO($this->db);
        $tz=new DateTimeZone('Asia/Ho_Chi_Minh');
        $padFrom=(new DateTimeImmutable($from,$tz))->modify('-2 days')->format('Y-m-d');
        $padTo=(new DateTimeImmutable($to,$tz))->modify('+2 days')->format('Y-m-d');
        $plans=WorkSessionPlanner::sessions($dao->assignments($emp,$padFrom,$padTo));
        $attendance=$this->dao->attendanceSessions($emp,$padFrom,$padTo);
        $legacy=$this->dao->legacyPunches($emp,$padFrom,$padTo);
        $out=[];
        foreach ($plans as $plan) {
            $date=$plan['start']->format('Y-m-d');
            $workDays=[];
            foreach ($plan['assignments'] as $assignment) {
                $workDate=$assignment['start']->format('Y-m-d');
                $workDays[$workDate]=($workDays[$workDate]??true)&&$assignment['type']==='TANG_CA';
            }
            if (!array_filter(array_keys($workDays),static fn($d)=>$d>=$from&&$d<=$to)) continue;
            $a=$plan['start']->format('Y-m-d H:i:s'); $b=$plan['end']->format('Y-m-d H:i:s');
            $early=$plan['start']->modify('-15 minutes')->format('Y-m-d H:i:s');
            $in='';$outTime='';$session=null;
            foreach ($attendance as $row) {
                if ($row['DuKienVao']===$a || (!empty($row['GioVao'])&&$row['GioVao']>=$early&&$row['GioVao']<$b)) {
                    if ($session!==null) { $in='00:00';$outTime='00:00';$session=null;break; }
                    $in=substr((string)$row['GioVao'],11,5); $outTime=substr((string)$row['GioRa'],11,5);
                    $session=(int)$row['MaPhien'];
                }
            }
            foreach ($legacy as $row) if ($row['GioVao']>=$early && $row['GioVao']<$b && $in==='') {
                $in=substr((string)$row['GioVao'],11,5);$outTime=substr((string)$row['GioRa'],11,5);break;
            }
            $first=$plan['assignments'][0];
            $out[]=['id'=>$first['assignment_id'],'emp'=>$emp,'date'=>$date,'start_at'=>substr($a,0,16),'end_at'=>substr($b,0,16),
                'planned_start'=>$a,'planned_end'=>$b,'session_id'=>$session,'in'=>$in,'out'=>$outTime,'label'=>implode(' + ',array_column($plan['assignments'],'shift_name')),
                'work_days'=>$workDays,'holiday_work'=>$workDays[$date]];
        }
        return $out;
    }
    private static function json(array $v): string { return json_encode($v,JSON_THROW_ON_ERROR|JSON_UNESCAPED_UNICODE); }
    private static function value(array $p,string $name): string { return is_scalar($p[$name]??null)?trim((string)$p[$name]):''; }
    private function selected(array $s,int $id): array {
        foreach ($s['shifts'] as $shift) if ((int)$shift['id']===$id) return $shift;
        throw new DomainException('Ca đã đổi hoặc không còn được phân.');
    }

    private static function correctable(array $shift,array $blocked): bool {
        foreach ($shift['work_days'] as $date=>$holidayWork) {
            if (isset($blocked['leave'][$shift['emp']][$date]) || (isset($blocked['holidays'][$date])&&!$holidayWork)) return false;
        }
        return true;
    }
    public static function guardWorkPlan(PDO $db,int $emp,array $plan): void {
        $workDays=[];
        foreach ($plan['assignments']??[] as $row) {
            $date=$row['start']->format('Y-m-d');
            $workDays[$date]=($workDays[$date]??true)&&$row['type']==='TANG_CA';
        }
        if (!$workDays) return;
        $days=array_keys($workDays);
        $blocked=self::exclusions($db,min($days),max($days),$emp);
        if (!self::correctable(['emp'=>$emp,'work_days'=>$workDays],$blocked)) throw new DomainException('Ca có ngày nghỉ phép hoặc ngày nghỉ chung không được phân làm lễ.');
    }
    private function guardCorrectable(array $shift): void {
        $dates=array_keys($shift['work_days']); $blocked=self::exclusions($this->db,min($dates),max($dates),(int)$shift['emp']);
        if (!self::correctable($shift,$blocked)) throw new DomainException('Ca có ngày nghỉ phép hoặc ngày nghỉ chung không được phân làm lễ.');
    }
    public function act(string $role,int $emp,int $actor,array $p): string {
        if (!self::available($this->db)) throw new DomainException('Cơ sở dữ liệu chưa cài đặt chức năng nghỉ phép.');
        if ($actor<1 || !in_array($role,['admin','employee'],true)) throw new DomainException('Bạn không có quyền thao tác này.');
        $action=self::value($p,'action');
        $admins=['holiday_save','holiday_delete','decide'];
        $self=['request_send','request_cancel'];
        if (!in_array($action,$role==='admin'?$admins:$self,true)) throw new DomainException('Bạn không có quyền thao tác này.');
        $now=$this->now();
        if ($this->db->inTransaction()) throw new LogicException('Leave workflow requires its own transaction.');
        $global='pbl4_leave_'.substr(hash('sha256',$this->dao->lockNamespace()),0,12);
        $this->lock($global);
        $attendanceLock=null;
        try {
            $target=$role==='employee'?$emp:null;
            $holidayDate=null;
            $year=(int)$now->format('Y');
            $rid=(int)self::value($p,'id');
            if (in_array($action,['decide','request_cancel'],true)) {
                $source=$this->dao->requestOwnerAndDate($rid);
                if (!$source || ($role==='employee'&&(int)$source['MaNV']!==$emp)) throw new DomainException('Không tìm thấy yêu cầu.');
                $target=(int)$source['MaNV']; $year=(int)substr((string)$source['TuNgay'],0,4);
            } elseif (in_array($action,['holiday_save','holiday_delete'],true)) {
                $holidayDate=self::value($p,'date');$year=(int)substr($holidayDate,0,4);
            } elseif (self::value($p,'type')==='correction') {
                $sid=(int)self::value($p,'shift_id');
                $workDate=$this->dao->assignmentDate($sid,$emp);
                if ($workDate===null) throw new DomainException('Không tìm thấy đúng ca làm của nhân viên.');
                $year=(int)substr($workDate,0,4);
            } else {
                $year=(int)substr(self::value($p,'from'),0,4);
            }
            if ($target!==null&&$target>0) {
                $key='pbl4_att_'.$target;$this->lock($key);$attendanceLock=$key;
            }
            $this->db->beginTransaction();
            $loadPlans=$action==='request_send'||($action==='decide' && self::value($p,'decision')==='approved');
            $s=$this->load($role,$emp,$year,$target,$holidayDate,$loadPlans);
            if ($target!==null&&!isset($s['employees'][$target])) throw new DomainException('Nhân viên không còn hoạt động.');
            $old=null;
            foreach ($s['requests'] as $r) if ($r['id']===$rid) { $old=$r;break; }
            $message=LeaveRules::act($s,$role,$emp,$p,$now->format('Y-m-d H:i'));
            if ($action==='holiday_save') {
                $this->dao->saveHoliday($holidayDate,$s['holidays'][$holidayDate]['name'],$actor,$now->format('Y-m-d H:i:s'));
            } elseif ($action==='holiday_delete') {
                $this->dao->deleteHoliday($holidayDate);
            } elseif ($action==='request_send') {
                $r=$s['requests'][array_key_last($s['requests'])];
                if ($r['type']==='correction') {
                    $shift=$this->selected($s,(int)$r['shift_id']);
                    $this->guardCorrectable($shift);
                    $r['planned_start']=$shift['planned_start']; $r['planned_end']=$shift['planned_end'];
                    if ($r['time_in']==='' && $shift['session_id']===null) throw new DomainException('Cần lượt vào của phiên trước khi đề nghị bổ sung giờ ra.');
                }
                $r['created_at']=$now->format('Y-m-d H:i:s'); unset($r['id']);
                $this->dao->insertRequest($r['emp'],$r['type'],$r['status'],$r['from'],$r['to'],self::json($r),$actor,$r['created_at']);
            } else {
                $r=null;
                foreach ($s['requests'] as $row) if ($row['id']===$rid) { $r=$row;break; }
                if (!$r || !$old) throw new DomainException('Không tìm thấy yêu cầu.');
                if ($r['type']==='correction' && $r['status']==='approved') {
                    $shift=$this->selected($s,(int)$r['shift_id']);
                    $this->guardCorrectable($shift);
                    if (($old['planned_start']??null)!==$shift['planned_start'] || ($old['planned_end']??null)!==$shift['planned_end'])
                        throw new DomainException('Giờ của ca đã thay đổi kể từ khi gửi yêu cầu.');
                    $manual=new ManualAttendanceService($this->db,fn()=>$now);
                    $session=$shift['session_id'];
                    $why='Yêu cầu #'.$rid.': '.mb_substr((string)$r['reason'],0,190,'UTF-8');
                    foreach (['in','out'] as $key) if ($r['time_'.$key]!=='') {
                        $time=LeaveRules::punchDate($r['time_'.$key],$shift['start_at'],$shift['end_at'],$shift[$key==='in'?'start_at':'end_at']);
                        $session=$manual->add($target,$shift['planned_start'],$session,$key,str_replace(' ','T',$time),$why,$actor,true);
                    }
                }
                if ($action==='decide') { $r['decision_by']='Quản trị #'.$actor;$r['decision_actor_id']=$actor; }
                if (!$this->dao->resolvePendingRequest($rid,$r['status'],self::json($r),$actor,$now->format('Y-m-d H:i:s'))) {
                    throw new DomainException('Yêu cầu đã được xử lý.');
                }
            }
            $this->db->commit();
            return $message;
        } catch (Throwable $e) {
            if ($this->db->inTransaction()) $this->db->rollBack();
            throw $e;
        } finally {
            if ($attendanceLock!==null) $this->dao->releaseLock($attendanceLock);
            $this->dao->releaseLock($global);
        }
    }
}
