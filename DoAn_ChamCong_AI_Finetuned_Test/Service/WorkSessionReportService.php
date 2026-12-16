<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/DAO/WorkSessionDAO.php';
require_once __DIR__ . '/WorkSessionPlanner.php';
require_once __DIR__ . '/AttendanceTimePolicy.php';
require_once __DIR__ . '/MonthlyAttendanceSummary.php';

/** Builds schedule/session history from the normalized work-session ledger. */
final class WorkSessionReportService
{
    private DateTimeZone $timezone;
    public function __construct(private PDO $pdo,?DateTimeZone $timezone=null,private ?Closure $clock=null){$this->timezone=$timezone??new DateTimeZone('Asia/Ho_Chi_Minh');}

    public function page(string $fromDate,string $toDate,?int $employeeId,?string $keyword,?string $status,int $limit,int $offset,bool $includeOvernightCarryIn=false):array
    {
        $dao=new WorkSessionDAO($this->pdo);$asOf=($this->clock?($this->clock)():new DateTimeImmutable('now',$this->timezone))->setTimezone($this->timezone);
        $queryFrom=(new DateTimeImmutable($fromDate,$this->timezone))->modify('-1 day')->format('Y-m-d');
        $queryTo=(new DateTimeImmutable($toDate,$this->timezone))->modify('+1 day')->format('Y-m-d');
        $mergeGap=$dao->mergeGapMinutes();
        $calendar=MonthlyAttendanceSummary::loadExclusions($this->pdo,$queryFrom,$queryTo,$employeeId);
        $rawAssignments=$dao->reportAssignments($queryFrom,$queryTo,$employeeId,$keyword);$byEmployee=[];
        foreach($rawAssignments as $a)$byEmployee[(string)$a['MaNV']][]=$a;
        $groups=[];
        foreach($byEmployee as $id=>$rows){
            foreach(WorkSessionPlanner::sessions($rows,$mergeGap) as $plan)$groups[$id][]=$plan;
        }

        $rows=[];$linkedAssignments=[];$rawSessions=$dao->reportSessions($queryFrom,$queryTo,$employeeId,$keyword);
        $rangeStart=new DateTimeImmutable($fromDate.' 00:00:00',$this->timezone);$rangeEnd=(new DateTimeImmutable($toDate.' 00:00:00',$this->timezone))->modify('+1 day');
        foreach($rawSessions as $session){
            $sessionId=(int)$session['MaPhien'];$assigned=$dao->sessionAssignments($sessionId);$plan=null;
            if($assigned!==[]){
                $plans=WorkSessionPlanner::sessions($assigned,$mergeGap);$plan=$plans[0]??null;
            }else{
                $actual=$session['GioVao']!==null?new DateTimeImmutable((string)$session['GioVao'],$this->timezone):null;
                foreach($groups[(string)$session['MaNV']]??[] as $candidate){
                    if($actual!==null&&$actual >= $candidate['start']->modify('-15 minutes')&&$actual < $candidate['end']){$plan=$candidate;$assigned=$candidate['assignments'];break;}
                }
            }
            if($plan===null){continue;}
            foreach($assigned as $a)$linkedAssignments[(int)($a['MaPhanCa']??$a['assignment_id'])]=true;
            if(!$this->inReportRange($plan,$rangeStart,$rangeEnd,$includeOvernightCarryIn))continue;
            $segments=$dao->sessionSegments($sessionId);
            if($segments===[]&&$session['GioVao']!==null)$segments=[['start'=>$session['GioVao'],'end'=>$session['GioRa']]];
            $rows[]=$this->makeRow($session,$plan,$assigned,$segments,$asOf);
        }

        // Regroup only uncovered assignments; a linked session must not hide an adjacent shift.
        foreach($byEmployee as $id=>$assignments){
            $buckets=[];
            $employeeCalendar=MonthlyAttendanceSummary::forEmployee($calendar,(int)$id);
            foreach($assignments as $assignment){
                if(isset($linkedAssignments[(int)$assignment['MaPhanCa']]))continue;
                $date=(string)$assignment['NgayLamViec'];
                $calendarStatus=MonthlyAttendanceSummary::noPunchStatus(
                    ['Ngay'=>$date,'LoaiCa'=>$assignment['LoaiCa']],$employeeCalendar,$asOf
                );
                // Never combine required work with a cancelled shift, or rest across dates.
                $key=$calendarStatus===null?'required':$date.' '.$calendarStatus;
                $buckets[$key]['status']=$calendarStatus;
                $buckets[$key]['assignments'][]=$assignment;
            }
            foreach($buckets as $bucket){
                foreach(WorkSessionPlanner::sessions($bucket['assignments'],$mergeGap) as $plan){
                    if(!$this->inReportRange($plan,$rangeStart,$rangeEnd,$includeOvernightCarryIn))continue;
                    $first=$plan['assignments'][0];
                    $base=['MaPhien'=>null,'MaNV'=>$id,'HoTen'=>$first['HoTen']??'','GioVao'=>null,'GioRa'=>null,'TrangThai'=>'SCHEDULED','HasImageIn'=>0,'HasImageOut'=>0];
                    $rows[]=$this->makeRow($base,$plan,$plan['assignments'],[],$asOf,$bucket['status']);
                }
            }
        }

        $summary=$this->summary($rows);$filtered=array_values(array_filter($rows,fn($r)=>$this->matchesStatus($r,$status)));
        usort($filtered,static function(array $a,array $b):int{
            $aPriority=!empty($a['IsAnomaly'])?0:1;$bPriority=!empty($b['IsAnomaly'])?0:1;
            return ($aPriority<=>$bPriority)
                ?:strcmp((string)($b['GioVao']??$b['DuKienVao']??''),(string)($a['GioVao']??$a['DuKienVao']??''))
                ?:($a['MaNV']<=>$b['MaNV'])?:((int)$b['MaPhien']<=>(int)$a['MaPhien']);
        });
        return ['rows'=>array_slice($filtered,max(0,$offset),max(1,$limit)),'total'=>count($filtered),'summary'=>$summary];
    }

    // Reports charge an overnight session to the date its scheduled work began.
    // The employee's Today panel can additionally show carry-in from the prior date.
    private function inReportRange(array $plan,DateTimeImmutable $start,DateTimeImmutable $end,bool $includeCarryIn):bool
    {
        return $plan['start']<$end && ($plan['start']>=$start || ($includeCarryIn && $plan['end']>$start));
    }

    private function makeRow(array $base,array $plan,array $assignments,array $segments,DateTimeImmutable $asOf,?string $calendarStatus=null):array
    {
        $start=$plan['start'];$end=$plan['end'];$actualIn=isset($base['GioVao'])&&$base['GioVao']!==null?new DateTimeImmutable((string)$base['GioVao'],$this->timezone):null;
        $actualOut=isset($base['GioRa'])&&$base['GioRa']!==null?new DateTimeImmutable((string)$base['GioRa'],$this->timezone):null;
        if($actualIn===null){
            $entry=$calendarStatus??($asOf >= $end?'Vắng ca':($asOf >= $start?'Chưa chấm vào':'Chưa đến giờ'));
        }else{
            $window=AttendanceTimePolicy::checkinWindow($actualIn,$start,$end,15,720);
            $late=max(0,(int)floor(($actualIn->getTimestamp()-$start->getTimestamp())/60));
            $entry=!$window['allowed']?'Bất thường':($late>0?'Đi trễ ('.$late.' phút)':'Đúng giờ');
        }
        if($actualOut===null)$exit=$actualIn===null?'--':($asOf >= $end?'Thiếu chấm ra':'Đang làm việc');
        else{$early=max(0,(int)floor(($end->getTimestamp()-$actualOut->getTimestamp())/60));$exit=$early>0?'Về sớm ('.$early.' phút)':'Đúng giờ';}
        $adjusted=[];foreach($segments as $s){if(!empty($s['start'])&&empty($s['end'])&&($base['TrangThai']??'')==='OPEN')$s['end']=$asOf->format('Y-m-d H:i:s');$adjusted[]=$s;}
        $assignments=array_map(static function(array $a):array{
            if(!isset($a['LoaiCa'])&&isset($a['type']))$a['LoaiCa']=$a['type'];
            return $a;
        },$assignments);
        $allocation=WorkSessionPlanner::allocate($adjusted,$assignments);
        $timeline=[];$previousEnd=null;
        foreach(WorkSessionPlanner::intervals($assignments) as $it){
            if($previousEnd!==null&&$it['start']>$previousEnd)$timeline[]=['name'=>'Nghỉ','type'=>'BREAK','start'=>$previousEnd,'end'=>$it['start']];
            $timeline[]=['name'=>(string)($it['TenCa']??''),'type'=>$it['type'],'start'=>$it['start'],'end'=>$it['end']];$previousEnd=$it['end'];
        }
        $anomaly=in_array($entry,['Bất thường','Vắng ca'],true)||$exit==='Thiếu chấm ra';
        $overall=$calendarStatus??($entry==='Vắng ca'?'Vắng ca':($anomaly?'Bất thường':($actualIn===null?$entry:($actualOut===null?'Đang làm việc':'Hoàn thành'))));
        $maPhien=$base['MaPhien']??null;
        return [
            'MaCC'=>$maPhien===null?null:(int)$maPhien,'MaPhien'=>$maPhien===null?null:(int)$maPhien,'EvidenceSource'=>'session',
            'MaNV'=>(int)($base['MaNV']??0),'HoTen'=>(string)($base['HoTen']??''),'Ngay'=>$start->format('Y-m-d'),
            'TenCa'=>implode(' + ',array_map(static fn($a)=>(string)($a['TenCa']??''),$assignments)),
            'GioBatDau'=>$start->format('H:i:s'),'GioKetThuc'=>$end->format('H:i:s'),'DuKienVao'=>$start->format('Y-m-d H:i:s'),'DuKienRa'=>$end->format('Y-m-d H:i:s'),
            'GioVao'=>$base['GioVao']??null,'GioRa'=>$base['GioRa']??null,'HasImageIn'=>(int)($base['HasImageIn']??0),'HasImageOut'=>(int)($base['HasImageOut']??0),
            'TrangThaiVao'=>$entry,'TrangThaiRa'=>$exit,'TrangThaiChung'=>$overall,'IsAnomaly'=>$anomaly,
            'Timeline'=>$timeline,'RegularSeconds'=>$allocation['regular_seconds'],'OvertimeSeconds'=>$allocation['overtime_seconds'],
        ];
    }

    private function matchesStatus(array $r,?string $status):bool
    {
        $in=(string)$r['TrangThaiVao'];$out=(string)$r['TrangThaiRa'];
        return match($status??''){
            ''=>true,'not_checked'=>in_array($in,['Vắng ca','Chưa chấm vào'],true),
            'anomalous'=>!empty($r['IsAnomaly']),'on_time_in'=>$in==='Đúng giờ','late'=>str_starts_with($in,'Đi trễ'),
            'working'=>$r['GioVao']!==null&&$r['GioRa']===null&&!$r['IsAnomaly'],'on_time_out'=>$r['GioRa']!==null&&$out==='Đúng giờ',
            'early'=>str_starts_with($out,'Về sớm'),'completed'=>$r['GioVao']!==null&&$r['GioRa']!==null,
            'missing_out'=>$out==='Thiếu chấm ra',default=>false,
        };
    }

    private function summary(array $rows):array
    {
        $ids=[];$result=['assigned_people'=>0,'on_time'=>0,'late'=>0,'early'=>0,'missing_due'=>0,'regular_seconds'=>0,'overtime_seconds'=>0];
        foreach($rows as $r){$ids[(int)$r['MaNV']]=true;if($r['TrangThaiVao']==='Đúng giờ')$result['on_time']++;if(str_starts_with((string)$r['TrangThaiVao'],'Đi trễ'))$result['late']++;if(str_starts_with((string)$r['TrangThaiRa'],'Về sớm'))$result['early']++;if($r['TrangThaiVao']==='Vắng ca'||str_starts_with((string)$r['TrangThaiRa'],'Thiếu'))$result['missing_due']++;$result['regular_seconds']+=(int)$r['RegularSeconds'];$result['overtime_seconds']+=(int)$r['OvertimeSeconds'];}
        $result['assigned_people']=count($ids);return $result;
    }
}
