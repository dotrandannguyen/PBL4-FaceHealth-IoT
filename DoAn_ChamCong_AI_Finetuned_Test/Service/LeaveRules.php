<?php
declare(strict_types=1);
require_once __DIR__ . "/AnnualLeavePolicy.php";
final class LeaveRules {
    private static function need(bool $ok, string $message): void {
        if (!$ok) throw new DomainException($message);
    }
    private static function value(array $p, string $key): string {
        return is_scalar($p[$key] ?? null) ? trim((string)$p[$key]) : '';
    }
    private static function amount(array $p, string $key, int $min, int $max): int {
        $v = self::value($p, $key);
        self::need((bool)preg_match('/^\d{1,10}$/D', $v) && (int)$v >= $min && (int)$v <= $max, 'Giá trị số không hợp lệ.');
        return (int)$v;
    }
    private static function date(array $p, string $key): string {
        $v = self::value($p, $key);
        self::need((bool)preg_match('/^(20[0-9]{2})-(\d{2})-(\d{2})$/D', $v, $m) && checkdate((int)$m[2], (int)$m[3], (int)$m[1]), 'Ngày không hợp lệ.');
        return $v;
    }
    private static function line(array $p, string $key, int $max, bool $required = true): string {
        $v = self::value($p, $key);
        self::need((!$required || $v !== '') && preg_match('/^.{0,'.$max.'}$/usD', $v) === 1, 'Nội dung trống hoặc vượt quá độ dài cho phép.');
        return $v;
    }
    public static function balance(array $s, int $emp, int $year): array {
        $policy=$s['leave_policies'][$year][$emp] ?? null;
        $twelfths=$policy!==null?(int)$policy['quota_twelfths']:max(0,(int)($s['quotas'][$year][$emp] ?? 0))*12;
        $used = 0;
        foreach ($s['requests'] as $r) {
            if ((int)$r['emp'] === $emp && $r['status'] === 'approved' && $r['type'] === 'leave' && (int)substr($r['from'], 0, 4) === $year) $used += count($r['days']);
        }
        return ['quota'=>$twelfths/12,'used'=>$used,'remaining'=>max(0,$twelfths-$used*12)/12,'policy'=>$policy,'quota_twelfths'=>$twelfths];
    }
    private static function days(array $s, int $emp, string $from, string $to): array {
        $days = [];
        foreach ($s['shifts'] as $shift) {
            if ((int)$shift['emp'] !== $emp) continue;
            foreach (array_keys($shift['work_days']??[$shift['date']=>false]) as $d) {
                if ($d < $from || $d > $to || isset($s['holidays'][$d])) continue;
                $punches=self::effectivePunches($s,$shift);
                self::need($punches['in'] === '' && $punches['out'] === '', 'Khoảng xin nghỉ có ca đã ghi nhận chấm công.');
                $days[$d] = $d;
            }
        }
        sort($days);
        self::need(count($days)>0, 'Không có ngày làm việc đủ điều kiện trong khoảng đã chọn.');
        return $days;
    }

    public static function effectivePunches(array $s, array $shift): array {
        $result=['in'=>(string)($shift['in']??''),'out'=>(string)($shift['out']??'')];
        $shiftId=(int)($shift['id']??0);
        if (!$shiftId) return $result;
        foreach ($s['requests'] as $r) {
            if ($r['type']!=='correction' || $r['status']!=='approved'
                || (int)($r['shift_id']??0)!==$shiftId || (int)$r['emp']!==(int)$shift['emp']) continue;
            foreach (['in','out'] as $key) {
                if ($result[$key]==='' && (string)($r['time_'.$key]??'')!=='') $result[$key]=(string)$r['time_'.$key];
            }
        }
        return $result;
    }
    public static function punchDate(string $hhmm, string $start, string $end, string $reference): string {
        $startDay=substr($start,0,10); $endDay=substr($end,0,10);
        $a=$startDay.' '.$hhmm;
        if ($startDay===$endDay) return $a;
        $b=$endDay.' '.$hhmm;
        $referenceTime=strtotime($reference);
        return abs(strtotime($a)-$referenceTime)<=abs(strtotime($b)-$referenceTime)?$a:$b;
    }
    private static function correction(array $s, int $emp, string $day, string $in, string $out, int $shiftId, string $now): array {
        foreach ([$in,$out] as $t) self::need($t==='' || (bool)preg_match('/^(?:[01]\d|2[0-3]):[0-5]\d$/D',$t),'Giờ phải có định dạng HH:MM.');
        self::need($in!=='' || $out!=='','Nhập ít nhất một giờ cần bổ sung.');
        $matches=array_values(array_filter($s['shifts'],static fn($v)=>(int)$v['emp']===$emp && $v['date']===$day && (!$shiftId||(int)($v['id']??0)===$shiftId)));
        self::need(count($matches)===1,'Không tìm thấy đúng ca làm của nhân viên.');
        $shift=$matches[0]; $shiftId=(int)($shift['id']??0);
        self::need($shiftId>0,'Ca làm chưa có mã hợp lệ.');
        $start=(string)($shift['start_at']??''); $end=(string)($shift['end_at']??'');
        self::need((bool)preg_match('/^\d{4}-\d{2}-\d{2} (?:[01]\d|2[0-3]):[0-5]\d$/D',$start)
            && (bool)preg_match('/^\d{4}-\d{2}-\d{2} (?:[01]\d|2[0-3]):[0-5]\d$/D',$end)
            && substr($start,0,10)===$day && $start<$end && strtotime($end)-strtotime($start)<=86400,
            'Giờ bắt đầu hoặc kết thúc ca không hợp lệ.');
        self::need($end<=$now,'Chỉ được bổ sung chấm công sau khi ca kết thúc.');
        self::need(!isset($s['holidays'][$day]) || !empty($shift['holiday_work']),'Không bổ sung chấm công cho ngày nghỉ chung không có ca làm lễ.');
        foreach ($s['requests'] as $r) {
            if ((int)$r['emp']===$emp && $r['type']==='leave' && $r['status']==='approved')
                self::need(!in_array($day,$r['days']??[],true),'Ca này thuộc ngày phép đã duyệt.');
        }
        $before=self::effectivePunches($s,$shift);
        self::need(($in===''||$before['in']==='')&&($out===''||$before['out']===''),'Không thể ghi đè giờ chấm công đã có.');
        $a=$in?:$before['in']; $b=$out?:$before['out'];
        $actualIn=$a===''?'':self::punchDate($a,$start,$end,$start);
        $actualOut=$b===''?'':self::punchDate($b,$start,$end,$end);
        self::need(($in===''||$actualIn<=$now)&&($out===''||$actualOut<=$now),'Không thể bổ sung giờ chấm công trong tương lai.');
        self::need($actualIn===''||$actualOut===''||$actualIn<$actualOut,'Giờ vào phải trước giờ ra.');
        $tz=new DateTimeZone('Asia/Ho_Chi_Minh');
        $earliest=(new DateTimeImmutable($start,$tz))->modify('-15 minutes')->format('Y-m-d H:i');
        $latest=(new DateTimeImmutable($end,$tz))->modify('+12 hours')->format('Y-m-d H:i');
        self::need($in===''||($actualIn>=$earliest&&$actualIn<$end),'Giờ vào phải nằm trong ca hoặc sớm tối đa 15 phút.');
        self::need($out===''||$actualOut<=$latest,'Giờ ra không được muộn hơn 12 giờ sau khi ca kết thúc.');
        return [$shiftId,$before['in'],$before['out'],array_keys($shift['work_days']??[$day=>false])];
    }
    private static function nonConflicting(array $requests,array $candidate): void {
        foreach ($requests as $r) {
            if ((int)$r['emp']!==(int)$candidate['emp'] || (int)$r['id']===(int)($candidate['id']??0)
                || !in_array($r['status'],['pending','approved'],true)) continue;
            if ($candidate['type']==='correction' && $r['type']==='correction') {
                if ($r['status']==='approved' || $r['from']!==$candidate['from']) continue;
                $existing=(int)($r['shift_id']??0); $requested=(int)($candidate['shift_id']??0);
                if ($existing && $requested && $existing!==$requested) continue;
            } else {
                $affected=static fn($v)=>$v['type']==='leave'?($v['days']??[]):($v['work_dates']??[$v['from']]);
                if (!array_intersect($affected($r),$affected($candidate))) continue;
            }
            throw new DomainException('Đã có yêu cầu đang chờ hoặc đã duyệt trùng ngày làm việc.');
        }
    }
    public static function act(array &$s, string $role, int $emp, array $p, ?string $now = null): string {
        $now ??= (new DateTimeImmutable("now", new DateTimeZone("Asia/Ho_Chi_Minh")))->format("Y-m-d H:i");
        $action = self::value($p,'action');
        $admin = in_array($action,['holiday_save','holiday_delete','quota_calculate','decide'],true);
        $employee = in_array($action,['request_send','request_cancel'],true);
        self::need(($admin && $role==='admin') || ($employee && $role==='employee' && isset($s['employees'][$emp])), 'Bạn không có quyền thao tác này.');
        if ($action==='holiday_save' || $action==='holiday_delete') {
            $d=self::date($p,'date');
            $exists=isset($s['holidays'][$d]);
            $save=$action==='holiday_save';
            self::need($save || $exists, 'Ngày nghỉ này không còn trong lịch.');
            if ($exists !== $save) foreach ($s['requests'] as $r) {
                if ($r['type'] !== 'leave' || $r['status'] !== 'approved' || $d < $r['from'] || $d > $r['to']) continue;
                foreach ($s['shifts'] as $shift) if ((int)$shift['emp']===(int)$r['emp'] && isset(($shift['work_days']??[$shift['date']=>false])[$d])) throw new DomainException('Ngày này ảnh hưởng đến đơn phép đã duyệt, không thể đổi ngày nghỉ chung.');
            }
            if ($save) $s['holidays'][$d]=['name'=>self::line($p,'name',120)];
            else unset($s['holidays'][$d]);
            return $save ? 'Đã lưu ngày nghỉ chung.' : 'Đã bỏ ngày nghỉ chung.';
        }
        if ($action==='quota_calculate') {
            $target=self::amount($p,'employee',1,2147483647);
            $year=self::amount($p,'year',2000,2099);
            $asOf=self::date($p,'as_of');
            self::need(isset($s['employees'][$target]), 'Không tìm thấy nhân viên.');
            self::need((int)substr($asOf,0,4)===$year && $asOf<=substr($now,0,10),'Ngày tính phải thuộc năm đã chọn và không ở tương lai.');
            $policy=AnnualLeavePolicy::calculate(self::value($p,'hired_on'),self::amount($p,'base_days',12,16),self::amount($p,'eligible_months',0,12),$asOf);
            self::need($policy['quota_twelfths']>=self::balance($s,$target,$year)['used']*12,'Phép tính ra không thể thấp hơn số ngày phép đã dùng.');
            $s['leave_policies'][$year][$target]=$policy+['applied_at'=>$now,'actor'=>'Quản trị demo'];
            return 'Đã tính và lưu phép năm.';
        }
        if ($action==='request_send') {
            $type=self::value($p,'type');
            self::need(in_array($type,['leave','correction'],true),'Loại yêu cầu không hợp lệ.');
            $shiftId=null;
            if ($type==='correction') {
                $shiftId=self::amount($p,'shift_id',1,2147483647);
                $matches=array_values(array_filter($s['shifts'],static fn($v)=>(int)$v['emp']===$emp && (int)($v['id']??0)===$shiftId));
                self::need(count($matches)===1,'Không tìm thấy đúng ca làm của nhân viên.');
                $from=self::date(['date'=>$matches[0]['date']],'date');
                foreach (['from','to'] as $key)
                    self::need(self::value($p,$key)==='' || self::date($p,$key)===$from,'Ngày bổ sung không khớp với ca đã chọn.');
                $to=$from;
            } else {
                $from=self::date($p,'from'); $to=self::date($p,'to');
            }
            self::need($from<=$to && substr($from,0,4)===substr($to,0,4), 'Chọn khoảng thời gian hợp lệ trong cùng một năm.');
            $reason=self::line($p,'reason',500);
            $in='';$out='';$days=[];$beforeIn='';$beforeOut='';$workDates=[];
            if ($type==='leave') {
                $days=self::days($s,$emp,$from,$to);
                $bal=self::balance($s,$emp,(int)substr($from,0,4));
                self::need((count($days)+$bal['used'])*12<=$bal['quota_twelfths'], 'Không đủ số ngày phép năm.');
            } else {
                self::need($from===$to,'Yêu cầu bổ sung chấm công chỉ áp dụng cho một ngày.');
                $in=self::value($p,'time_in'); $out=self::value($p,'time_out');
                [$shiftId,$beforeIn,$beforeOut,$workDates]=self::correction($s,$emp,$from,$in,$out,$shiftId,$now);
            }
            $id=$s['nextId']++;
            $request=['id'=>$id,'emp'=>$emp,'type'=>$type,'from'=>$from,'to'=>$to,'reason'=>$reason,'status'=>'pending','note'=>'','days'=>$days,'time_in'=>$in,'time_out'=>$out,'work_dates'=>$workDates,'shift_id'=>$shiftId,'before_in'=>$beforeIn,'before_out'=>$beforeOut];
            self::nonConflicting($s['requests'],$request);
            $s['requests'][]=$request;
            return 'Đã gửi yêu cầu.';
        }
        $id=self::amount($p,'id',1,2147483647);
        foreach ($s['requests'] as $i=>$r) {
            if ((int)$r['id']!==$id) continue;
            self::need($action!=='request_cancel'||(int)$r['emp']===$emp,'Không tìm thấy yêu cầu của bạn.');
            self::need($r['status']==='pending','Yêu cầu đã được xử lý.');
            if ($action==='request_cancel') {
                $s['requests'][$i]['status']='cancelled';
                return 'Đã hủy yêu cầu.';
            }
            $d=self::value($p,'decision');
            self::need(in_array($d,['approved','rejected'],true),'Quyết định không hợp lệ.');
            $note=self::line($p,'note',500,$d==='rejected');
            if ($d==='approved' && $r['type']==='leave') {
                $days=self::days($s,(int)$r['emp'],$r['from'],$r['to']);
                $bal=self::balance($s,(int)$r['emp'],(int)substr($r['from'],0,4));
                self::need((count($days)+$bal['used'])*12<=$bal['quota_twelfths'],'Số ngày phép còn lại không đủ để duyệt.');
                self::nonConflicting($s['requests'],array_replace($r,['days'=>$days]));
                $s['requests'][$i]['days']=$days;
            } elseif ($d==='approved') {
                [$sid,$beforeIn,$beforeOut,$workDates]=self::correction($s,(int)$r['emp'],$r['from'],$r['time_in'],$r['time_out'],(int)($r['shift_id']??0),$now);
                self::nonConflicting($s['requests'],array_replace($r,['shift_id'=>$sid,'work_dates'=>$workDates]));
                $s['requests'][$i]['work_dates']=$workDates;
                $s['requests'][$i]['shift_id']=$sid;
                $s['requests'][$i]['before_in']=$beforeIn;
                $s['requests'][$i]['before_out']=$beforeOut;
            }
            $s['requests'][$i]['status']=$d;
            $s['requests'][$i]['note']=$note;
            $s['requests'][$i]['decision_by']='Quản trị demo';
            $s['requests'][$i]['decision_at']=$now;
            return $d==='approved'?'Đã duyệt yêu cầu.':'Đã từ chối yêu cầu.';
        }
        throw new DomainException('Không tìm thấy yêu cầu.');
    }
}
