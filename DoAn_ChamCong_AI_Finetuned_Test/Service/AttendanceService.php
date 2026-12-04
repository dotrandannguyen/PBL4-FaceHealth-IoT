<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/BO/AttendanceBO.php';
require_once __DIR__ . '/AttendanceTimePolicy.php';
require_once __DIR__ . '/../Model/DAO/WorkSessionDAO.php';
require_once __DIR__ . '/WorkSessionAttendanceService.php';

final class AttendanceService
{
    private AttendanceBO $attendance;
    private DateTimeZone $timezone;
    private int $earlyCheckinMinutes;
    private int $latestCheckinMinutes;
    private bool $allowEarlyCheckout;
    private int $minimumCheckoutMinutes;
    private ?Closure $clock;

    public function __construct(?AttendanceBO $attendance = null, ?DateTimeZone $timezone = null, ?int $earlyCheckinMinutes = null, ?bool $allowEarlyCheckout = null, ?Closure $clock = null, ?int $minimumCheckoutMinutes = null)
    {
        $this->attendance = $attendance ?? new AttendanceBO();
        $this->timezone = $timezone ?? new DateTimeZone('Asia/Ho_Chi_Minh');
        $configuredMinutes = getenv('ATTENDANCE_EARLY_CHECKIN_MINUTES');
        $this->earlyCheckinMinutes = max(0, min(180, $earlyCheckinMinutes ?? (is_numeric($configuredMinutes) ? (int)$configuredMinutes : 15)));
        $latestConfigured = getenv('ATTENDANCE_LATEST_CHECKIN_MINUTES_AFTER_START');
        $this->latestCheckinMinutes = max(1, min(720, is_numeric($latestConfigured) ? (int)$latestConfigured : 720));
        $configuredEarlyCheckout = getenv('ATTENDANCE_ALLOW_EARLY_CHECKOUT');
        $this->allowEarlyCheckout = $allowEarlyCheckout ?? ($configuredEarlyCheckout === false || $configuredEarlyCheckout === '1');
        $configuredMinimumCheckout = getenv('ATTENDANCE_MIN_CHECKOUT_AFTER_CHECKIN_MINUTES');
        $this->minimumCheckoutMinutes = max(0, min(720, $minimumCheckoutMinutes ?? (is_numeric($configuredMinimumCheckout) ? (int)$configuredMinimumCheckout : 5)));
        $this->clock = $clock;
    }

    /** Apply schedule rules using the trusted server clock in Vietnam time. */
    public function process(int $employeeId, int $deviceId, ?string $image, string $intent = 'CHECK_IN'): array
    {
        if (!in_array($intent, ['AUTO', 'CHECK_IN', 'CHECK_OUT'], true)) return $this->error('Loại lượt chấm công không hợp lệ.');
        $pdo = Database::getConnection();
        if ($intent === 'AUTO' && !WorkSessionDAO::schemaAvailable($pdo)) {
            return $this->error('Không thể tự xác định lượt chấm công vì sổ phiên làm việc chưa được cài đặt.');
        }
        if (WorkSessionDAO::schemaAvailable($pdo)) {
            return (new WorkSessionAttendanceService(
                $pdo, $this->timezone, $this->earlyCheckinMinutes, $this->latestCheckinMinutes,
                $this->allowEarlyCheckout, $this->minimumCheckoutMinutes, $this->clock
            ))->process($employeeId, $deviceId, $image, $intent);
        }
        $ownsTransaction = !$pdo->inTransaction();
        $now = $this->clock === null ? new DateTimeImmutable('now', $this->timezone) : ($this->clock)();
        $now = $now->setTimezone($this->timezone);
        $today = $now->format('Y-m-d');
        $lockName = null;
        if ($pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql') {
            // One lock per employee also serializes check-in/out across midnight.
            $lockName = 'pbl4_att_' . $employeeId;
            $lock = $pdo->prepare('SELECT GET_LOCK(:lock_name, 5)');
            $lock->execute(['lock_name' => $lockName]);
            if ((int)$lock->fetchColumn() !== 1) {
                return $this->error('Một lượt chấm công khác đang được xử lý. Vui lòng thử lại.');
            }
        }

        try {
            if ($ownsTransaction) $pdo->beginTransaction();
            if (!$this->attendance->employeeExists($employeeId)) {
                return $this->finish($pdo, $ownsTransaction, $this->error('Không tìm thấy nhân viên đang làm việc.'));
            }

            $yesterday = $now->modify('-1 day')->format('Y-m-d');
            $overnight = $this->attendance->findOpenOvernightRecord($employeeId, $yesterday);
            if ($overnight !== null) {
                if ($intent === 'CHECK_IN') return $this->finish($pdo, $ownsTransaction, ['action' => 'active', 'status' => 'success', 'message' => 'Phiên qua đêm vẫn đang mở. Chọn Kết thúc phiên khi rời nơi làm việc.']);
                $overnightStart = $this->shiftBoundary($yesterday, (string)$overnight['GioBatDau'], false);
                $end = $this->shiftBoundary($yesterday, (string)$overnight['GioKetThuc'], true);
                if ($end <= $overnightStart) $end = $end->modify('+1 day');
                $latestCheckout = $end->modify('+12 hours');
                $overnightCheckin = new DateTimeImmutable((string)$overnight['GioVao'], $this->timezone);
                $validWindow = AttendanceTimePolicy::checkinWindow(
                    $overnightCheckin, $overnightStart, $end,
                    $this->earlyCheckinMinutes, $this->latestCheckinMinutes
                );
                if (!$validWindow['allowed']) {
                    return $this->finish($pdo, $ownsTransaction, $this->error('Lượt check-in ca qua đêm nằm ngoài khung giờ hợp lệ; cần quản lý kiểm tra.'));
                }
                if ($now < $overnightCheckin || $now > $latestCheckout) {
                    return $this->finish($pdo, $ownsTransaction, $this->error('Lượt chấm công ca qua đêm trước chưa được hoàn tất; cần quản lý kiểm tra.'));
                }
                $tooSoon = $this->checkoutTooSoon($overnightCheckin, $now);
                if ($tooSoon !== null) return $this->finish($pdo, $ownsTransaction, $tooSoon);
                $this->attendance->updateCheckout((int)$overnight['MaCC'], $image, $now->format('Y-m-d H:i:s'));
                return $this->finish($pdo, $ownsTransaction, $this->success('checkout', $overnight));
            }

            $shiftDate = $today;
            $shift = $this->attendance->findEmployeeShift($employeeId, $today);
            if ($shift === null) {
                // An overnight shift is assigned to its start date. If no check-in
                // exists yet, still accept a valid first check-in after midnight.
                $previousShift = $this->attendance->findEmployeeShift($employeeId, $yesterday);
                if ($previousShift !== null
                    && substr((string)$previousShift['GioKetThuc'], 0, 8) <= substr((string)$previousShift['GioBatDau'], 0, 8)) {
                    $previousStart = $this->shiftBoundary($yesterday, (string)$previousShift['GioBatDau'], false);
                    $previousEnd = $this->shiftBoundary($yesterday, (string)$previousShift['GioKetThuc'], true);
                    if ($previousEnd <= $previousStart) $previousEnd = $previousEnd->modify('+1 day');
                    if ($now >= $previousStart && $now < $previousEnd) {
                        $shift = $previousShift;
                        $shiftDate = $yesterday;
                    }
                }
            }
            if ($shift === null) {
                return $this->finish($pdo, $ownsTransaction, $this->error('Nhân viên chưa được phân ca trong khung giờ hiện tại.'));
            }
            $start = $this->shiftBoundary($shiftDate, (string)$shift['GioBatDau'], false);
            $end = $this->shiftBoundary($shiftDate, (string)$shift['GioKetThuc'], true);
            if ($end <= $start) $end = $end->modify('+1 day');
            $record = $this->attendance->findRecordForShift(
                $employeeId, (int)$shift['MaCa'], $shiftDate,
                $start->format('Y-m-d H:i:s'), $end->format('Y-m-d H:i:s')
            );

            if ($record === null) {
                if ($intent === 'CHECK_OUT') return $this->finish($pdo, $ownsTransaction, $this->error('Không có phiên làm việc đang mở để kết thúc.'));
                $window = AttendanceTimePolicy::checkinWindow($now, $start, $end, $this->earlyCheckinMinutes, $this->latestCheckinMinutes);
                if (!$window['allowed'] && $window['reason'] === 'TOO_EARLY') {
                    return $this->finish($pdo, $ownsTransaction, $this->error('Chưa đến giờ chấm công. Có thể check-in từ ' . $window['opens_at']->format('H:i') . '.'));
                }
                if (!$window['allowed']) {
                    $message = match ($window['reason']) {
                        'TOO_LATE' => 'Đã quá thời hạn check-in của ca; cần quản lý xác minh trước khi ghi công.',
                        default => 'Đã qua giờ kết thúc ca; không thể tạo lượt check-in mới.',
                    };
                    return $this->finish($pdo, $ownsTransaction, $this->error($message));
                }
                $this->attendance->insertCheckin($employeeId, $deviceId, (int)$shift['MaCa'], $image, $now->format('Y-m-d H:i:s'));
                return $this->finish($pdo, $ownsTransaction, $this->success('checkin', $shift));
            }

            if ($record['GioVao'] !== null && $record['GioRa'] === null) {
                if ($intent === 'CHECK_IN') return $this->finish($pdo, $ownsTransaction, ['action' => 'active', 'status' => 'success', 'message' => 'Phiên làm việc đang mở. Chọn Kết thúc phiên khi rời nơi làm việc.']);
                // Never turn an already-invalid check-in into a checkout. This
                // protects legacy rows such as 00:08 for an 08:00 shift from
                // being silently completed by the next face match.
                $recordedCheckin = new DateTimeImmutable((string)$record['GioVao'], $this->timezone);
                $recordedWindow = AttendanceTimePolicy::checkinWindow(
                    $recordedCheckin,
                    $start,
                    $end,
                    $this->earlyCheckinMinutes,
                    $this->latestCheckinMinutes
                );
                if (!$recordedWindow['allowed']) {
                    return $this->finish($pdo, $ownsTransaction, $this->error('Lượt check-in đã lưu nằm ngoài khung ca hợp lệ; chưa tự động ghi check-out. Cần quản lý kiểm tra.'));
                }
                $tooSoon = $this->checkoutTooSoon($recordedCheckin, $now);
                if ($tooSoon !== null) return $this->finish($pdo, $ownsTransaction, $tooSoon);
                if (!$this->allowEarlyCheckout && $now < $end) {
                    return $this->finish($pdo, $ownsTransaction, $this->error('Chưa đến giờ check-out theo ca làm việc.'));
                }
                $this->attendance->updateCheckout((int)$record['MaCC'], $image, $now->format('Y-m-d H:i:s'));
                return $this->finish($pdo, $ownsTransaction, $this->success('checkout', $shift));
            }

            if ($intent === 'CHECK_OUT') return $this->finish($pdo, $ownsTransaction, $this->error('Không có phiên làm việc đang mở để kết thúc.'));
            return $this->finish($pdo, $ownsTransaction, [
                'action' => 'completed', 'status' => 'success',
                'message' => 'Đã hoàn tất chấm công hôm nay.', 'MaCa' => (int)$shift['MaCa'], 'TenCa' => (string)$shift['TenCa'],
            ]);
        } catch (Throwable $exception) {
            error_log('Attendance write rejected after exception: ' . $exception->getMessage());
            return $this->fail($pdo, $ownsTransaction, 'Không thể ghi chấm công. Vui lòng thử lại hoặc báo quản lý.');
        } finally {
            if ($lockName !== null) {
                try { $release = $pdo->prepare('SELECT RELEASE_LOCK(:lock_name)'); $release->execute(['lock_name' => $lockName]); }
                catch (Throwable $exception) { error_log('Attendance advisory lock release failed: ' . $exception->getMessage()); }
            }
        }
    }

    private function checkoutTooSoon(DateTimeImmutable $checkin, DateTimeImmutable $now): ?array
    {
        if ($this->minimumCheckoutMinutes === 0) return null;
        $notBefore = $checkin->modify('+' . $this->minimumCheckoutMinutes . ' minutes');
        if ($now >= $notBefore) return null;
        return $this->error('Vừa check-in; lượt check-out chỉ được ghi sau ' . $notBefore->format('H:i:s') . '.');
    }

    private function shiftBoundary(string $date, string $time, bool $end): DateTimeImmutable
    {
        $normalized = substr($time, 0, 8);
        $value = DateTimeImmutable::createFromFormat('!Y-m-d H:i:s', $date . ' ' . $normalized, $this->timezone);
        if ($value === false) throw new RuntimeException('Invalid shift time configuration');
        return $value;
    }

    private function success(string $action, array $shift): array
    {
        $label = $action === 'checkin' ? 'vào' : 'ra';
        return ['action' => $action, 'status' => 'success', 'message' => 'Chấm công ' . $label . ' thành công — Ca: ' . (string)$shift['TenCa'], 'MaCa' => (int)$shift['MaCa'], 'TenCa' => (string)$shift['TenCa']];
    }

    private function error(string $message): array { return ['action' => 'error', 'status' => 'error', 'message' => $message]; }

    private function finish(PDO $pdo, bool $ownsTransaction, array $result): array
    {
        if ($ownsTransaction && $pdo->inTransaction()) $pdo->commit();
        return $result;
    }

    private function fail(PDO $pdo, bool $ownsTransaction, string $message): array
    {
        if ($ownsTransaction && $pdo->inTransaction()) $pdo->rollBack();
        return $this->error($message);
    }
}
