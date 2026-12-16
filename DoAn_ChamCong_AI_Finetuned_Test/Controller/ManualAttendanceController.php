<?php
declare(strict_types=1);
require_once __DIR__ . '/AuthController.php';
require_once __DIR__ . '/../Security/CsrfToken.php';
require_once __DIR__ . '/../Service/ManualAttendanceService.php';

final class ManualAttendanceController
{
    public function store(): void
    {
        AuthController::requireAdmin();
        if (!CsrfToken::isValid()) {
            http_response_code(403);
            exit('Phiên xác nhận không hợp lệ. Hãy tải lại trang Chấm công.');
        }
        $positive=static fn(mixed $v)=>filter_var($v,FILTER_VALIDATE_INT,['options'=>['min_range'=>1]]);
        $input=static fn(string $key):string=>is_string($_POST[$key]??null)?$_POST[$key]:'';
        $employee=$positive($_POST['employee']??null);
        $actor=$positive($_SESSION['user_id']??null);
        $id=$input('session')===''?null:$positive($input('session'));
        $start=$input('planned_start');
        try {
            if ($employee===false || $actor===false || $id===false) throw new DomainException('Không tìm thấy ca cần bổ sung.');
            ManualAttendanceService::forApplicationWrites()->add($employee,$start,$id,$input('kind'),$input('time'),$input('reason'),$actor);
            $_SESSION['manual_attendance_notice']=['ok'=>true,'text'=>'Đã lưu lượt chấm công bổ sung.'];
        } catch (DomainException $e) {
            $_SESSION['manual_attendance_notice']=['ok'=>false,'text'=>$e->getMessage()];
        } catch (Throwable $e) {
            error_log('Manual attendance write failed.');
            $_SESSION['manual_attendance_notice']=['ok'=>false,'text'=>'Không thể lưu lượt bổ sung. Vui lòng tải lại bảng.'];
        }
        $date=substr($start,0,10);
        $query=['action'=>'attendance'];
        if (preg_match('/\A\d{4}-\d{2}-\d{2}\z/',$date)) $query+=['from_date'=>$date,'to_date'=>$date];
        if ($employee!==false) $query['employee_id']=$employee;
        header('Location: /?'.http_build_query($query),true,303);
    }
}
