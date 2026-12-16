<?php
declare(strict_types=1);

require_once __DIR__ . '/AuthController.php';
require_once __DIR__ . '/../Security/CsrfToken.php';
require_once __DIR__ . '/../Service/LeaveManagementService.php';

final class LeaveController
{
    public function handle(string $method, bool $writesEnabled): void
    {
        AuthController::requireAuthenticated();
        header('Cache-Control: private, no-store');
        $isAdmin = ($_SESSION['is_admin'] ?? false) === true;
        $role = $isAdmin ? 'admin' : 'employee';
        $emp = $isAdmin ? 0 : (int)$_SESSION['ma_nv'];
        $actor = (int)$_SESSION['user_id'];
        $pageTitle = $isAdmin ? 'Nghỉ & yêu cầu' : 'Yêu cầu của tôi';
        $today = (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Y-m-d');
        $year = filter_var($_GET['year'] ?? null, FILTER_VALIDATE_INT, ['options'=>['min_range'=>2020, 'max_range'=>2099]]);
        $year = $year === false ? (int)substr($today, 0, 4) : $year;
        $tab = $_GET['tab'] ?? 'requests';
        if (!in_array($tab, ['calendar', 'leave', 'requests'], true)) {
            $tab = 'requests';
        }
        $csrf = CsrfToken::token();
        $state = ['employees'=>[], 'holidays'=>[], 'requests'=>[]];
        $balances = $correctionOptions = $annualDefaults = [];
        $flash = $_SESSION['leave_notice'] ?? null;
        unset($_SESSION['leave_notice']);
        $available = false;

        if ($method === 'POST') {
            if (!CsrfToken::isValid()) {
                http_response_code(403);
                exit('Phiên xác nhận không hợp lệ. Hãy tải lại trang.');
            }
            try {
                if (!$writesEnabled) {
                    throw new DomainException('Ứng dụng đang ở chế độ chỉ đọc.');
                }
                $service = LeaveManagementService::forApplication(true);
                if (!$service->isInstalled()) {
                    throw new DomainException('Chưa cập nhật cơ sở dữ liệu cho mục nghỉ và yêu cầu.');
                }
                $operation = $_POST['action'] ?? null;
                $allowed = $isAdmin
                    ? ['holiday_save','holiday_delete','quota_calculate','decide']
                    : ['request_send','request_cancel'];
                if (!is_string($operation) || !in_array($operation, $allowed, true)) {
                    http_response_code(403);
                    exit('Bạn không có quyền thao tác này.');
                }
                $message = $service->act($role, $emp, $actor, $_POST);
                $_SESSION['leave_notice'] = ['type'=>'ok','text'=>$message];
            } catch (DomainException $e) {
                $_SESSION['leave_notice'] = ['type'=>'error','text'=>$e->getMessage()];
            } catch (Throwable $e) {
                error_log('LeaveController write failed: ' . get_class($e));
                $_SESSION['leave_notice'] = ['type'=>'error','text'=>'Chưa lưu được yêu cầu. Vui lòng thử lại.'];
            }
            header('Location: /?' . http_build_query(['action'=>'leave','tab'=>$tab,'year'=>$year]), true, 303);
            return;
        }

        try {
            $svc = LeaveManagementService::forApplication();
            if ($svc->isInstalled()) {
                $state = $svc->state($role, $emp, $year) + $state;
                foreach ($state['employees'] as $id => $name) {
                    $balances[$id] = $svc->balance($state, (int)$id, $year);
                }
                $correctionOptions = $state['correctionOptions'] ?? [];
                $available = true;
            }
        } catch (Throwable $e) {
            error_log('LeaveController read failed: ' . get_class($e));
            http_response_code(503);
            $flash = ['type'=>'error','text'=>'Tạm thời không tải được dữ liệu nghỉ và yêu cầu.'];
        }

        require __DIR__ . '/../View/leave/index.php';
    }
}
