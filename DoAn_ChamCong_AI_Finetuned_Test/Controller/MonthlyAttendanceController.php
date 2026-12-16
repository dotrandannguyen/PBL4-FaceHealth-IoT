<?php
declare(strict_types=1);

require_once __DIR__ . '/AuthController.php';
require_once __DIR__ . '/../Model/BO/AttendanceBO.php';
require_once __DIR__ . '/../Model/BO/WorkSessionReportBO.php';
require_once __DIR__ . '/../Service/MonthlyAttendanceSummary.php';

final class MonthlyAttendanceController
{
    public function index(): void
    {
        AuthController::requireAdmin();
        $pageTitle = 'Tổng hợp công tháng';
        $currentMonth = (new DateTimeImmutable('now', new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Y-m');
        $month = $this->query('month');
        $month = $month === '' && !isset($_GET['month']) ? $currentMonth : $month;
        $range = MonthlyAttendanceSummary::range($month);
        $employeeFilterMalformed = isset($_GET['employee_id']) && !is_string($_GET['employee_id']);
        $employeeQuery = $this->query('employee_id');
        $selectedId = $employeeQuery === '' ? null : filter_var($employeeQuery, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        $errors = [];
        $employees = $report = [];
        $export = $this->query('format') === 'csv';
        if ($range === null) {
            $errors[] = 'Tháng không hợp lệ.';
        }

        try {
            $attendance = new AttendanceBO();
            $employees = $attendance->findEmployees();
            $knownIds = array_map(static fn(array $e): int => (int)$e['MaNV'], $employees);
            if ($employeeFilterMalformed || $selectedId === false || ($selectedId !== null && !in_array($selectedId, $knownIds, true))) {
                $errors[] = 'Nhân viên không hợp lệ.';
                $selectedId = null;
            }
            if ($errors === [] && $range !== null) {
                [$from, $to] = $range;
                $exclusions = MonthlyAttendanceSummary::applicationExclusions($from, $to, $selectedId);
                $ledger = new WorkSessionReportBO();
                $rows = $ledger->isLedgerAvailable()
                    ? $ledger->page($from, $to, $selectedId, null, null, PHP_INT_MAX, 0)['rows']
                    : $attendance->findHistory($from, $to, $selectedId);
                $byEmployee = [];
                foreach ($rows as $row) {
                    $byEmployee[(int)$row['MaNV']][] = $row;
                }
                foreach ($employees as $employee) {
                    $id = (int)$employee['MaNV'];
                    if ($selectedId !== null && $selectedId !== $id) {
                        continue;
                    }
                    $report[] = [
                        'code' => 'NV' . str_pad((string)$id, 3, '0', STR_PAD_LEFT),
                        'name' => (string)$employee['HoTen'],
                        'totals' => MonthlyAttendanceSummary::build($byEmployee[$id] ?? [], $from, $to, null, MonthlyAttendanceSummary::forEmployee($exclusions, $id)),
                    ];
                }
            }
        } catch (Throwable $exception) {
            error_log('Monthly admin attendance read failed: ' . $exception->getMessage());
            http_response_code(500);
            $errors[] = 'Không thể tải tổng hợp công tháng. Vui lòng thử lại.';
        }

        if ($export && $errors === []) {
            $this->export($month, $report);
            return;
        }
        if ($errors !== [] && http_response_code() !== 500) {
            http_response_code(400);
        }
        require __DIR__ . '/../View/attendance/monthly.php';
    }

    private function query(string $key): string
    {
        $value = $_GET[$key] ?? '';
        return is_string($value) ? trim($value) : '';
    }

    private function export(string $month, array $report): void
    {
        header('Content-Type: text/csv; charset=UTF-8');
        header('Content-Disposition: attachment; filename="tong-hop-cong-' . $month . '.csv"');
        header('Cache-Control: private, no-store');
        header('X-Content-Type-Options: nosniff');
        $output = fopen('php://output', 'wb');
        if ($output === false) {
            return;
        }
        fwrite($output, "\xEF\xBB\xBF");
        fputcsv($output, ['Tháng', 'Mã nhân viên', 'Nhân viên', 'Ngày có đủ lượt', 'Giờ làm', 'Tăng ca', 'Đi trễ', 'Về sớm', 'Nghỉ chung (ngày)', 'Nghỉ phép (ngày)', 'Vắng ca'], ',', '"', '');
        foreach ($report as $row) {
            $t = $row['totals'];
            fputcsv($output, [
                $month,
                $row['code'],
                self::csvSafeText($row['name']),
                $t['work_days'],
                MonthlyAttendanceSummary::formatDuration($t['worked_seconds']),
                MonthlyAttendanceSummary::formatDuration($t['overtime_seconds']),
                $t['late'],
                $t['early'],
                $t['holidays'],
                $t['leave_days'],
                $t['absent'],
            ], ',', '"', '');
        }
        fclose($output);
    }

    private static function csvSafeText(string $value): string
    {
        return preg_match('/^(?:[\t\r\n]|[\p{Z}\x{FEFF}\x00-\x20]*[=+@\-])/u', $value) === 1 ? "'" . $value : $value;
    }
}
