<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/BO/AttendanceBO.php';
require_once __DIR__ . '/../Service/AttendanceTimePolicy.php';
require_once __DIR__ . '/../Model/BO/ScanHistoryBO.php';
require_once __DIR__ . '/AuthController.php';
require_once __DIR__ . '/../Service/ManualAttendanceService.php';
require_once __DIR__ . '/../Security/CsrfToken.php';
require_once __DIR__ . '/../Service/AttendanceService.php';
require_once __DIR__ . '/../Model/BO/WorkSessionReportBO.php';
require_once __DIR__ . '/../Service/CameraFrameClient.php';

final class AttendanceController
{
    private AttendanceBO $attendance;
    private ScanHistoryBO $scanHistory;
    private AttendanceService $service;
    private WorkSessionReportBO $workSessionReport;
    private CameraFrameClient $camera;

    public function __construct()
    {
        $this->attendance = new AttendanceBO();
        $this->scanHistory = new ScanHistoryBO();
        $this->service = new AttendanceService();
        $this->workSessionReport = new WorkSessionReportBO();
        $this->camera = new CameraFrameClient();
    }

    /** Lọc và phân trang dữ liệu chấm công theo ngày, nhân viên hoặc từ khóa. */
    public function index(): void
    {
        AuthController::requireAdmin();

        $activeTab = (string)($_GET['tab'] ?? 'attendance');
        if ($activeTab === 'scan_history') {
            $this->scanHistoryIndex();
            return;
        }
        if ($activeTab === 'live') {
            // The admin attendance history no longer embeds a second camera.
            // Keep the old URL compatible by sending it to the dedicated kiosk.
            header('Location: /?action=man-hinh-cham-cong', true, 302);
            return;
        }
        if ($activeTab !== 'attendance') {
            http_response_code(404);
            return;
        }

        $today = (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Y-m-d');
        $fromDate = trim((string)($_GET['from_date'] ?? $today));
        $toDate = trim((string)($_GET['to_date'] ?? $today));
        $employeeId = null;
        $errors = [];
        $attendanceRows = [];
        $attendanceSummary = null;
        $workSessionLedgerActive = false;
        $employees = [];
        $error = null;
        $keyword = trim((string)($_GET['keyword'] ?? ''));
        $status = trim((string)($_GET['status'] ?? ''));
        $allowedStatuses = ['', 'not_checked', 'anomalous', 'on_time_in', 'late', 'working', 'on_time_out', 'early', 'completed'];
        $page = filter_var($_GET['page'] ?? 1, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        $limit = filter_var($_GET['limit'] ?? 20, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1, 'max_range' => 100]]);
        $page = is_int($page) ? $page : 1;
        $limit = is_int($limit) ? $limit : 20;

        if (filter_var($_GET['page'] ?? 1, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]) === false) {
            $errors['page'] = 'Trang không hợp lệ.';
        }
        if (filter_var($_GET['limit'] ?? 20, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1, 'max_range' => 100]]) === false) {
            $errors['limit'] = 'Số dòng mỗi trang không hợp lệ.';
        }
        if (mb_strlen($keyword, 'UTF-8') > 100) {
            $errors['keyword'] = 'Từ khóa không được vượt quá 100 ký tự.';
        }
        if (!in_array($status, $allowedStatuses, true)) {
            $errors['status'] = 'Trạng thái chấm công không hợp lệ.';
            $status = '';
        }

        if ($fromDate === '') {
            $fromDate = $toDate;
        }
        if ($toDate === '') {
            $toDate = $fromDate;
        }
        if (!$this->isValidDate($fromDate)) {
            $errors['from_date'] = 'Ngày bắt đầu không hợp lệ.';
        }
        if (!$this->isValidDate($toDate)) {
            $errors['to_date'] = 'Ngày kết thúc không hợp lệ.';
        }
        if ($errors === [] && $fromDate > $toDate) {
            $errors['date_range'] = 'Ngày bắt đầu phải nhỏ hơn hoặc bằng ngày kết thúc.';
        }

        $rawEmployeeId = trim((string)($_GET['employee_id'] ?? ''));
        if ($rawEmployeeId !== '') {
            $parsedEmployeeId = filter_var($rawEmployeeId, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
            if (!is_int($parsedEmployeeId)) {
                $errors['employee_id'] = 'Nhân viên không hợp lệ.';
            } else {
                $employeeId = $parsedEmployeeId;
            }
        }

        if ($errors !== []) {
            http_response_code(422);
        }

        $totalRows = 0;
        $totalPages = 1;
        try {
            $employees = $this->attendance->findEmployees();
            if ($errors === []) {
                $isDaily = $fromDate === $toDate;
                $workSessionLedgerActive = $this->workSessionReport->isLedgerAvailable();
                if ($workSessionLedgerActive) {
                    $requestedPage = $page;
                    $result = $this->workSessionReport->page($fromDate, $toDate, $employeeId, $keyword === '' ? null : $keyword, $status === '' ? null : $status, $limit, ($page - 1) * $limit);
                    $totalRows = $result['total'];
                    $totalPages = max(1, (int)ceil($totalRows / $limit));
                    $page = min($page, $totalPages);
                    if ($page !== $requestedPage) {
                        $result = $this->workSessionReport->page($fromDate, $toDate, $employeeId, $keyword === '' ? null : $keyword, $status === '' ? null : $status, $limit, ($page - 1) * $limit);
                    }
                    $attendanceRows = $result['rows'];
                    $attendanceSummary = $result['summary'];
                } else {
                    $totalRows = $isDaily
                        ? $this->attendance->countDaily($fromDate, $employeeId, $keyword, $status)
                        : $this->attendance->countHistory($fromDate, $toDate, $employeeId, $keyword, $status);
                    $totalPages = max(1, (int)ceil($totalRows / $limit));
                    $page = min($page, $totalPages);
                    $offset = ($page - 1) * $limit;
                    $attendanceRows = $isDaily
                        ? $this->attendance->findDaily($fromDate, $employeeId, $keyword, $limit, $offset, $status)
                        : $this->attendance->findHistory($fromDate, $toDate, $employeeId, $keyword, $limit, $offset, $status);
                    foreach ($attendanceRows as &$row) {
                        $statuses = $this->calculateStatuses($row['GioBatDau'] ?? null, $row['GioKetThuc'] ?? null, $row['GioVao'] ?? null, $row['GioRa'] ?? null);
                        $row['TrangThaiVao'] = $statuses['entry'];
                        $row['TrangThaiRa'] = $statuses['exit'];
                    }
                    unset($row);
                    usort($attendanceRows, static function (array $left, array $right): int {
                        $leftAbnormal = ($left['TrangThaiVao'] ?? '') === 'Bất thường' ? 0 : 1;
                        $rightAbnormal = ($right['TrangThaiVao'] ?? '') === 'Bất thường' ? 0 : 1;
                        return $leftAbnormal <=> $rightAbnormal;
                    });
                }
            }
        } catch (Throwable $exception) {
            error_log('Attendance page read failed: ' . $exception->getMessage());
            http_response_code(500);
            $error = 'Không thể tải dữ liệu chấm công. Vui lòng kiểm tra kết nối cơ sở dữ liệu.';
        }

        $isDaily = $fromDate === $toDate;
        $pageTitle = 'Chấm công';
        [$manualEnabled,$manualAudit] = $workSessionLedgerActive
            ? ManualAttendanceService::displayMetadata($attendanceRows) : [false,[]];
        $manualCsrf = $manualEnabled ? CsrfToken::token() : '';
        $manualNow = (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Y-m-d H:i:s');
        $manualNotice = $_SESSION['manual_attendance_notice'] ?? null;
        unset($_SESSION['manual_attendance_notice']);
        require __DIR__ . '/../View/attendance/index.php';
    }

    /** JSON feed chỉ đọc cho bảng lượt chấm công mới nhất trên màn hình giám sát. */
    public function liveAttendanceFeed(): void
    {
        AuthController::requireAdmin();
        try {
            $this->jsonResponse([
                'success' => true,
                'recent' => $this->attendance->findRecentPunches(6),
                'server_time' => (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('H:i:s d/m/Y'),
            ], 200);
        } catch (Throwable $exception) {
            error_log('Live attendance feed read failed: ' . $exception->getMessage());
            $this->jsonResponse([
                'success' => false,
                'message' => 'Không thể cập nhật dữ liệu chấm công.',
            ], 503);
        }
    }

    /** Filter and render the administrator-only rejected-scan history. */
    private function scanHistoryIndex(): void
    {
        $date = trim((string)($_GET['date'] ?? ''));
        $employeeId = null;
        $deviceId = null;
        $reason = trim((string)($_GET['reason'] ?? ''));
        $errors = [];
        $scanRows = [];
        $error = null;
        $page = filter_var($_GET['page'] ?? 1, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        $limit = filter_var($_GET['limit'] ?? 20, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1, 'max_range' => 100]]);
        $page = is_int($page) ? $page : 1;
        $limit = is_int($limit) ? $limit : 20;

        if (filter_var($_GET['page'] ?? 1, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]) === false) {
            $errors['page'] = 'Trang không hợp lệ.';
        }
        if (filter_var($_GET['limit'] ?? 20, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1, 'max_range' => 100]]) === false) {
            $errors['limit'] = 'Số dòng mỗi trang không hợp lệ.';
        }
        if ($date !== '' && !$this->isValidDate($date)) {
            $errors['date'] = 'Ngày không hợp lệ.';
        }
        foreach (['employee_id', 'device_id'] as $queryKey) {
            $rawId = trim((string)($_GET[$queryKey] ?? ''));
            if ($rawId === '') {
                continue;
            }
            $parsedId = filter_var($rawId, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
            if (!is_int($parsedId)) {
                $errors[$queryKey] = 'Giá trị bộ lọc không hợp lệ.';
                continue;
            }
            if ($queryKey === 'employee_id') {
                $employeeId = $parsedId;
            } else {
                $deviceId = $parsedId;
            }
        }
        $reasonLabels = [];

        $filters = [
            'date' => $date === '' ? null : $date,
            'employee_id' => $employeeId,
            'device_id' => $deviceId,
            'reason' => $reason === '' ? null : $reason,
        ];
        $employees = [];
        $devices = [];
        $totalRows = 0;
        $totalPages = 1;
        if ($errors !== []) {
            http_response_code(422);
        }
        try {
            $reasonLabels = $this->scanHistory->reasonLabels();
            if ($reason !== '' && !array_key_exists($reason, $reasonLabels)) {
                $errors['reason'] = 'Lý do quét không hợp lệ.';
                http_response_code(422);
            }
            $employees = $this->attendance->findEmployees();
            $devices = $this->scanHistory->findDevices();
            if ($errors === []) {
                $totalRows = $this->scanHistory->countFiltered($filters);
                $totalPages = max(1, (int)ceil($totalRows / $limit));
                $page = min($page, $totalPages);
                $scanRows = $this->scanHistory->findPaginated($filters, $limit, ($page - 1) * $limit);
            }
        } catch (Throwable $exception) {
            error_log('Scan history page read failed: ' . $exception->getMessage());
            http_response_code(500);
            $error = 'Không thể tải lịch sử quét. Vui lòng kiểm tra kết nối cơ sở dữ liệu.';
        }

        $activeTab = 'scan_history';
        $pageTitle = 'Lịch sử quét thất bại';
        require __DIR__ . '/../View/attendance/index.php';
    }

    /** Trả ảnh vào/ra của một bản ghi; chỉ Admin được truy cập và binary không lưu lại thành file. */
    public function sendEvidence(string $type): void
    {
        AuthController::requireAdmin();
        $attendanceId = filter_var(
            $_GET['id'] ?? null,
            FILTER_VALIDATE_INT,
            ['options' => ['min_range' => 1]]
        );
        if (!is_int($attendanceId) || !in_array($type, ['in', 'out'], true)) {
            http_response_code(404);
            exit('Không tìm thấy ảnh bằng chứng.');
        }

        try {
            $image = $this->attendance->findEvidence($attendanceId, $type, (string)($_GET['source'] ?? '') === 'session');
        } catch (Throwable $exception) {
            error_log('Attendance evidence read failed: ' . $exception->getMessage());
            http_response_code(500);
            exit('Không thể tải ảnh bằng chứng.');
        }

        if ($image === null) {
            http_response_code(404);
            exit('Không tìm thấy ảnh bằng chứng.');
        }

        $mimeType = (new finfo(FILEINFO_MIME_TYPE))->buffer($image);
        if (!is_string($mimeType) || !str_starts_with($mimeType, 'image/')) {
            http_response_code(404);
            exit('Dữ liệu ảnh không hợp lệ.');
        }

        header('Content-Type: ' . $mimeType);
        header('Content-Length: ' . strlen($image));
        header('Cache-Control: private, no-store');
        header('X-Content-Type-Options: nosniff');
        echo $image;
    }

    /** Return a scan JPEG only to Admin; raw image bytes never enter HTML. */
    public function sendScanHistoryImage(): void
    {
        AuthController::requireAdmin();
        $scanId = filter_var($_GET['id'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        if (!is_int($scanId)) {
            http_response_code(404);
            exit('Không tìm thấy ảnh lần quét.');
        }

        try {
            $image = $this->scanHistory->findImageById($scanId);
        } catch (Throwable $exception) {
            error_log('Scan history image read failed: ' . $exception->getMessage());
            http_response_code(500);
            exit('Không thể tải ảnh lần quét.');
        }
        if ($image === null) {
            http_response_code(404);
            exit('Không tìm thấy ảnh lần quét.');
        }

        header('Content-Type: image/jpeg');
        header('Content-Length: ' . strlen($image));
        header('Cache-Control: private, no-store');
        header('X-Content-Type-Options: nosniff');
        echo $image;
    }

    /** Xử lý API chấm công: đọc MaNV/MaTB, lấy ảnh từ camera nội bộ và giao nghiệp vụ cho service. */
    public function recordApi(): void
    {
        $this->jsonResponse([
            'status' => 'error',
            'code' => 'RECOGNITION_SESSION_REQUIRED',
            'message' => 'API chấm công bằng mã nhân viên trực tiếp đã ngừng. Hãy dùng phiên nhận diện khuôn mặt hợp lệ.',
        ], 410);
    }

    private function calculateStatuses(?string $shiftStart, ?string $shiftEnd, ?string $checkIn, ?string $checkOut): array
    {
        $early = max(0, min(180, (int)(getenv('ATTENDANCE_EARLY_CHECKIN_MINUTES') ?: 15)));
        $latest = max(1, min(720, (int)(getenv('ATTENDANCE_LATEST_CHECKIN_MINUTES_AFTER_START') ?: 720)));
        return AttendanceTimePolicy::classify($shiftStart, $shiftEnd, $checkIn, $checkOut, $early, $latest);
    }

    private function isValidDate(string $value): bool
    {
        $date = DateTimeImmutable::createFromFormat('!Y-m-d', $value);
        $errors = DateTimeImmutable::getLastErrors();

        return $date !== false
            && $date->format('Y-m-d') === $value
            && ($errors === false || ($errors['warning_count'] === 0 && $errors['error_count'] === 0));
    }

    private function jsonResponse(array $payload, int $status): void
    {
        http_response_code($status);
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: no-store');
        echo json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
    }
}


