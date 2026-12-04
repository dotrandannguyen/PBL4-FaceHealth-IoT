<?php
declare(strict_types=1);
require_once __DIR__ . '/../Model/DAO/WorkSessionDAO.php';
require_once __DIR__ . '/WorkSessionPlanner.php';
require_once __DIR__ . '/AttendanceTimePolicy.php';

final class WorkSessionAttendanceService
{
    public function __construct(private PDO $pdo,private DateTimeZone $timezone,private int $earlyMinutes,private int $latestMinutes,private bool $allowEarlyCheckout,private int $minimumCheckoutMinutes,private ?Closure $clock=null){}

    public function process(int $employeeId, int $deviceId, ?string $image, string $intent = 'AUTO'): array
    {
        if (!in_array($intent, ['AUTO', 'CHECK_IN', 'CHECK_OUT'], true)) {
            return $this->error('Loại lượt chấm công không hợp lệ.');
        }

        $dao = new WorkSessionDAO($this->pdo);
        $ownsTransaction = !$this->pdo->inTransaction();
        $now = ($this->clock ? ($this->clock)() : new DateTimeImmutable('now', $this->timezone))
            ->setTimezone($this->timezone);
        $lockName = null;
        if ($this->pdo->getAttribute(PDO::ATTR_DRIVER_NAME) === 'mysql') {
            $lockName = 'pbl4_att_' . $employeeId;
            $query = $this->pdo->prepare('SELECT GET_LOCK(:name,5)');
            $query->execute(['name' => $lockName]);
            if ((int)$query->fetchColumn() !== 1) {
                return $this->error('Một lượt chấm công khác đang được xử lý. Vui lòng thử lại.');
            }
        }

        try {
            if ($ownsTransaction) $this->pdo->beginTransaction();
            if (!$dao->employeeIsActive($employeeId)) {
                return $this->finish($ownsTransaction, $this->error('Không tìm thấy nhân viên đang làm việc.'));
            }

            $assignments = $dao->assignments(
                $employeeId,
                $now->modify('-1 day')->format('Y-m-d'),
                $now->modify('+1 day')->format('Y-m-d')
            );
            $sessions = $assignments ? WorkSessionPlanner::sessions($assignments, $dao->mergeGapMinutes()) : [];
            $chosen = null;
            foreach ($sessions as $candidate) {
                $start = $candidate['start'];
                $end = $candidate['end'];
                if ($now < $start->modify('-' . $this->earlyMinutes . ' minutes') || $now >= $end) continue;
                $window = AttendanceTimePolicy::checkinWindow($now, $start, $end, $this->earlyMinutes, $this->latestMinutes);
                if ($window['allowed']) {
                    $chosen = $candidate;
                    break;
                }
            }

            $open = $dao->findOpen($employeeId);
            if ($open !== null) {
                $plannedEnd = new DateTimeImmutable((string)$open['DuKienRa'], $this->timezone);
                if ($now > $plannedEnd->modify('+12 hours')) {
                    $dao->markMissingOut((int)$open['MaPhien']);
                    $open = null;
                }
            }

            if ($open !== null && $intent === 'AUTO') {
                $plannedEnd = new DateTimeImmutable((string)$open['DuKienRa'], $this->timezone);
                if ($chosen !== null && $chosen['start'] > $plannedEnd) {
                    // A later separated shift proves the previous checkout was missed.
                    // Preserve the missing time instead of inventing one.
                    $dao->markMissingOut((int)$open['MaPhien']);
                    $open = null;
                } elseif ($now >= $plannedEnd) {
                    if (!$dao->close((int)$open['MaPhien'], $now, $image)) {
                        return $this->finish($ownsTransaction, $this->error('Phiên đã được đóng bởi một lượt chấm công khác.'));
                    }
                    return $this->finish($ownsTransaction, [
                        'action' => 'checkout',
                        'status' => 'success',
                        'MaPhien' => (int)$open['MaPhien'],
                        'message' => 'Đã tự ghi nhận kết thúc phiên theo lịch ca.',
                    ]);
                } else {
                    return $this->finish($ownsTransaction, [
                        'action' => 'active',
                        'status' => 'success',
                        'message' => 'Phiên làm việc đang diễn ra.',
                    ]);
                }
            } elseif ($open !== null && $intent === 'CHECK_IN') {
                return $this->finish($ownsTransaction, [
                    'action' => 'active',
                    'status' => 'success',
                    'message' => 'Phiên làm việc đang diễn ra.',
                ]);
            } elseif ($open !== null && $intent === 'CHECK_OUT') {
                $in = new DateTimeImmutable((string)$open['GioVao'], $this->timezone);
                $plannedEnd = new DateTimeImmutable((string)$open['DuKienRa'], $this->timezone);
                if ($now < $in->modify('+' . $this->minimumCheckoutMinutes . ' minutes')) {
                    return $this->finish($ownsTransaction, $this->error('Vừa check-in; chưa thể kết thúc phiên.'));
                }
                if (!$this->allowEarlyCheckout && $now < $plannedEnd) {
                    return $this->finish($ownsTransaction, $this->error('Chưa đến giờ kết thúc phiên theo lịch.'));
                }
                if (!$dao->close((int)$open['MaPhien'], $now, $image)) {
                    return $this->finish($ownsTransaction, $this->error('Phiên đã được đóng bởi một lượt chấm công khác.'));
                }
                return $this->finish($ownsTransaction, [
                    'action' => 'checkout',
                    'status' => 'success',
                    'MaPhien' => (int)$open['MaPhien'],
                    'message' => 'Chấm công ra thành công.',
                ]);
            }

            if ($intent === 'CHECK_OUT') {
                return $this->finish($ownsTransaction, $this->error('Không có phiên làm việc đang mở để kết thúc.'));
            }

            if ($chosen === null) {
                if ($intent === 'AUTO') {
                    foreach ($sessions as $candidate) {
                        if ($now < $candidate['start']->modify('-' . $this->earlyMinutes . ' minutes')) {
                            return $this->finish($ownsTransaction, [
                                'action' => 'waiting',
                                'status' => 'success',
                                'message' => 'Đang chờ đến thời điểm của ca tiếp theo.',
                            ]);
                        }
                    }
                    $last = $dao->lastSession($employeeId);
                    if ($last !== null && $last['GioRa'] !== null) {
                        return $this->finish($ownsTransaction, [
                            'action' => 'completed',
                            'status' => 'success',
                            'message' => 'Đã hoàn tất các ca đã phân trong ngày.',
                        ]);
                    }
                }
                return $this->finish($ownsTransaction, $this->error('Không có phiên làm việc hợp lệ để chấm công vào thời điểm này.'));
            }

            $last = $dao->lastSession($employeeId);
            if ($last && $last['GioRa'] !== null) {
                $lastOut = new DateTimeImmutable((string)$last['GioRa'], $this->timezone);
                if ($now->getTimestamp() - $lastOut->getTimestamp() < 60) {
                    return $this->finish($ownsTransaction, [
                        'action' => 'active',
                        'status' => 'success',
                        'message' => 'Đã ghi nhận kết thúc phiên. Hệ thống đang chờ lượt ca tiếp theo.',
                    ]);
                }
            }

            $sessionId = $dao->create($employeeId, $deviceId, $chosen, $now, $image);
            return $this->finish($ownsTransaction, [
                'action' => 'checkin',
                'status' => 'success',
                'MaPhien' => $sessionId,
                'TenCa' => implode(' + ', array_map(static fn($assignment) => (string)($assignment['TenCa'] ?? ''), $chosen['assignments'])),
                'message' => 'Chấm công vào phiên làm việc thành công.',
            ]);
        } catch (Throwable $exception) {
            if ($ownsTransaction && $this->pdo->inTransaction()) $this->pdo->rollBack();
            error_log('Work-session attendance failed: ' . $exception->getMessage());
            return $this->error('Không thể ghi chấm công phiên. Vui lòng thử lại hoặc báo quản lý.');
        } finally {
            if ($lockName !== null) {
                try {
                    $query = $this->pdo->prepare('SELECT RELEASE_LOCK(:name)');
                    $query->execute(['name' => $lockName]);
                } catch (Throwable) {
                    // The MySQL connection also releases its advisory lock on close.
                }
            }
        }
    }

    private function finish(bool $owns,array $result):array{if($owns&&$this->pdo->inTransaction())$this->pdo->commit();return $result;}
    private function error(string $message):array{return ['action'=>'error','status'=>'error','message'=>$message];}
}
