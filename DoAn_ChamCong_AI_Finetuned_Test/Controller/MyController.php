<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/BO/MyBO.php';
require_once __DIR__ . '/../Model/BO/HealthBO.php';
require_once __DIR__ . '/../Service/AttendanceTimePolicy.php';
require_once __DIR__ . '/../Service/MonthlyAttendanceSummary.php';
require_once __DIR__ . '/AuthController.php';

final class MyController
{
    private const PAGE_SIZE = 10;

    private MyBO $my;

    public function __construct()
    {
        $this->my = new MyBO();
    }

    /** Tải profile và dữ liệu self-service theo MaNV trong session hiện tại. */
    public function index(): void
    {
        if (($_SESSION['is_admin'] ?? false) === true) {
            AuthController::requireAdmin();
            header('Location: /?action=dashboard', true, 302);
            exit;
        }
        AuthController::requireEmployee();

        $employeeId = filter_var($_SESSION['ma_nv'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        if (!is_int($employeeId)) {
            $this->forbidden();
        }

        $fromDate = $this->queryText('from_date');
        $toDate = $this->queryText('to_date');
        $activeTab = $this->queryText('tab');
        if (!in_array($activeTab, ['today', 'history', 'monitoring'], true)) {
            $activeTab = 'today';
        }
        if ($activeTab === 'monitoring' && !array_key_exists('from_date', $_GET) && !array_key_exists('to_date', $_GET)) {
            [$fromDate, $toDate] = HealthBO::recentRange(20);
        }
        $healthPresets = $activeTab === 'monitoring' ? [10 => HealthBO::recentRange(10), 20 => HealthBO::recentRange(20)] : [];
        $pageInput = $this->queryText('page') ?: '1';
        $page = filter_var($pageInput, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1, 'max_range' => 1000000]]);
        $page = is_int($page) ? $page : 1;
        $errors = [];
        foreach (['from_date', 'to_date'] as $key) {
            $value = $key === 'from_date' ? $fromDate : $toDate;
            if ($value !== '' && !$this->isValidDate($value)) {
                if ($key === 'from_date') {
                    $fromDate = '';
                } else {
                    $toDate = '';
                }
                $errors[$key] = 'Ngày không hợp lệ.';
            }
        }
        if ($fromDate !== '' && $toDate !== '' && $fromDate > $toDate) {
            $errors['date_range'] = 'Ngày bắt đầu không được sau ngày kết thúc.';
            $fromDate = $toDate = '';
        }

        $profile = null;
        $today = ['shift' => null, 'attendance' => null];
        $attendanceRows = $healthRows = $healthStatistics = [];
        $totalRows = 0;
        $error = null;
        $todayDate = (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Y-m-d');
        $monthMode = $activeTab === 'history' && ($this->queryText('month') !== '' || ($fromDate === '' && $toDate === ''));
        $selectedMonth = substr($todayDate, 0, 7);
        $monthlySummary = null;
        if ($monthMode) {
            $requestedMonth = $this->queryText('month');
            $range = $requestedMonth === '' ? null : MonthlyAttendanceSummary::range($requestedMonth);
            if ($range !== null) {
                $selectedMonth = $requestedMonth;
            } elseif ($requestedMonth !== '') {
                $errors['month'] = 'Tháng không hợp lệ. Đang hiển thị tháng hiện tại.';
            }
            [$fromDate, $toDate] = MonthlyAttendanceSummary::range($selectedMonth);
        }
        try {
            $profile = $this->my->findProfile($employeeId);
            if ($profile === null) {
                $this->forbidden();
            }
            $today = $this->my->findToday($employeeId, $todayDate);
            if ($activeTab === 'history') {
                if ($monthMode) {
                    $monthRows = array_values(array_filter(
                        $this->my->findAttendanceHistory($employeeId, $fromDate, $toDate, PHP_INT_MAX, 0),
                        static fn(array $row): bool => MonthlyAttendanceSummary::inRange($row, $fromDate, $toDate)
                    ));
                    $calendar = MonthlyAttendanceSummary::forEmployee(
                        MonthlyAttendanceSummary::applicationExclusions($fromDate, $toDate, $employeeId),
                        $employeeId
                    );
                    $monthlySummary = MonthlyAttendanceSummary::build($monthRows, $fromDate, $toDate, null, $calendar);
                    $totalRows = count($monthRows);
                    $page = min($page, max(1, (int)ceil($totalRows / self::PAGE_SIZE)));
                    $attendanceRows = array_slice($monthRows, ($page - 1) * self::PAGE_SIZE, self::PAGE_SIZE);
                    foreach ($attendanceRows as &$monthRow) {
                        $calendarStatus = MonthlyAttendanceSummary::noPunchStatus($monthRow, $calendar);
                        if ($calendarStatus !== null) {
                            $monthRow['Statuses'] = ['entry' => $calendarStatus, 'exit' => '—', 'overall' => $calendarStatus];
                        }
                    }
                    unset($monthRow);
                } else {
                    $totalRows = $this->my->countAttendanceHistory($employeeId, $fromDate, $toDate);
                    $page = min($page, max(1, (int)ceil($totalRows / self::PAGE_SIZE)));
                    $attendanceRows = $this->my->findAttendanceHistory($employeeId, $fromDate, $toDate, self::PAGE_SIZE, ($page - 1) * self::PAGE_SIZE);
                }
            }
            if ($activeTab === 'monitoring') {
                $healthRows = $this->my->findHealth($employeeId);
                if ($errors === []) {
                    $healthStatistics = (new HealthBO())->statusStatistics($employeeId, $fromDate, $toDate);
                }
            }
        } catch (Throwable $exception) {
            error_log('Self-service read failed: ' . $exception->getMessage());
            http_response_code(500);
            $error = 'Không thể tải dữ liệu cá nhân. Vui lòng thử lại sau.';
        }

        foreach ($attendanceRows as &$row) {
            if (!isset($row['Statuses'])) $row['Statuses'] = $this->calculateStatuses(
                $row['GioBatDau'] ?? null, $row['GioKetThuc'] ?? null, $row['GioVao'] ?? null, $row['GioRa'] ?? null
            );
        }
        unset($row);

        $todayStatuses = $this->calculateStatuses(
            $today['shift']['GioBatDau'] ?? null,
            $today['shift']['GioKetThuc'] ?? null,
            $today['attendance']['GioVao'] ?? null,
            $today['attendance']['GioRa'] ?? null
        );
        $today['statuses'] = $todayStatuses;
        $today['summary'] = $this->aggregateStatus($todayStatuses, $today['shift'] !== null, $today['attendance']);
        $totalPages = max(1, (int)ceil($totalRows / self::PAGE_SIZE));
        $pageTitle = 'Trang của tôi';
        require __DIR__ . '/../View/employee/my.php';
    }

    /** Trả ảnh chấm công chỉ sau khi xác nhận bản ghi thuộc MaNV trong session. */
    public function sendEvidence(string $type): void
    {
        AuthController::requireEmployee();
        $employeeId = filter_var($_SESSION['ma_nv'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        $attendanceId = filter_var($_GET['id'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        if (!is_int($employeeId) || !is_int($attendanceId) || !in_array($type, ['in', 'out'], true)) {
            $this->notFound();
        }

        try {
            $image = $this->my->findOwnedEvidence($attendanceId, $employeeId, $type, (string)($_GET['source'] ?? '') === 'session');
        } catch (Throwable $exception) {
            error_log('Self-service evidence read failed: ' . $exception->getMessage());
            http_response_code(500);
            exit('Không thể tải ảnh bằng chứng.');
        }
        if ($image === null) {
            $this->notFound();
        }

        $mimeType = (new finfo(FILEINFO_MIME_TYPE))->buffer($image);
        if (!is_string($mimeType) || !str_starts_with($mimeType, 'image/')) {
            $this->notFound();
        }
        header('Content-Type: ' . $mimeType);
        header('Content-Length: ' . strlen($image));
        header('Cache-Control: private, no-store');
        header('X-Content-Type-Options: nosniff');
        echo $image;
    }

    private function calculateStatuses(?string $shiftStart, ?string $shiftEnd, ?string $checkIn, ?string $checkOut): array
    {
        $early = max(0, min(180, (int)(getenv('ATTENDANCE_EARLY_CHECKIN_MINUTES') ?: 15)));
        $latest = max(1, min(720, (int)(getenv('ATTENDANCE_LATEST_CHECKIN_MINUTES_AFTER_START') ?: 720)));
        return AttendanceTimePolicy::classify($shiftStart, $shiftEnd, $checkIn, $checkOut, $early, $latest);
    }

    private function aggregateStatus(array $statuses, bool $hasShift, ?array $attendance): string
    {
        if ($attendance === null) {
            return 'Chưa chấm công';
        }
        if ($hasShift) {
            return $statuses['overall'];
        }

        return !empty($attendance['GioRa']) ? 'Đã chấm công ra' : 'Đang làm việc';
    }

    private function queryText(string $key): string
    {
        $value = $_GET[$key] ?? '';

        return is_string($value) || is_numeric($value) ? trim((string)$value) : '';
    }

    private function isValidDate(string $value): bool
    {
        $date = DateTimeImmutable::createFromFormat('!Y-m-d', $value);
        $errors = DateTimeImmutable::getLastErrors();

        return $date !== false
            && $date->format('Y-m-d') === $value
            && ($errors === false || ($errors['warning_count'] === 0 && $errors['error_count'] === 0));
    }

    private function forbidden(): void
    {
        http_response_code(403);
        $authUser = [
            'display_name' => (string)($_SESSION['display_name'] ?? ''),
            'role' => (string)($_SESSION['role'] ?? ''),
        ];
        $pageTitle = 'Không đủ quyền';
        require __DIR__ . '/../View/auth/forbidden.php';
        exit;
    }

    private function notFound(): void
    {
        http_response_code(404);
        exit('Không tìm thấy ảnh bằng chứng.');
    }
}


