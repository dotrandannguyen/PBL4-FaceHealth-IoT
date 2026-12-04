<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/ShiftDAO.php';
require_once __DIR__ . '/../ShiftModel.php';

/** Business validation for shifts and assignments; DAO retains atomic persistence and lock checks. */
final class ShiftBO extends DataBO
{
    protected static function daoClass(): string { return ShiftDAO::class; }

    public function saveAssignment(int $employeeId, int $shiftId, string $date): void
    {
        $this->requirePositiveId($employeeId, 'employee');
        $this->requirePositiveId($shiftId, 'shift');
        $this->requireDate($date, 'work date');
        $this->dao->saveAssignment($employeeId, $shiftId, $date);
    }

    public function bulkAssign(array $employeeIds, int $shiftId, string $startDate, string $endDate, array $weekdays): array
    {
        $employeeIds = $this->normalizeIds($employeeIds, 'employee');
        $this->requirePositiveId($shiftId, 'shift');
        $start = $this->requireDate($startDate, 'start date');
        $end = $this->requireDate($endDate, 'end date');
        if ($start > $end) {
            throw new InvalidArgumentException('Từ ngày phải trước hoặc bằng đến ngày.');
        }
        if ((int)$start->diff($end)->days > 365) {
            throw new InvalidArgumentException('Khoảng phân ca không được vượt quá 366 ngày.');
        }
        $weekdays = array_values(array_unique(array_map('intval', $weekdays)));
        if ($weekdays === [] || array_diff($weekdays, range(1, 7)) !== []) {
            throw new InvalidArgumentException('Vui lòng chọn ít nhất một thứ hợp lệ trong tuần.');
        }
        $hasApplicableDay = false;
        for ($day = $start; $day <= $end; $day = $day->modify('+1 day')) {
            if (in_array((int)$day->format('N'), $weekdays, true)) {
                $hasApplicableDay = true;
                break;
            }
        }
        if (!$hasApplicableDay) {
            throw new InvalidArgumentException('Khoảng ngày không có thứ nào được chọn.');
        }
        return $this->dao->bulkAssign($employeeIds, $shiftId, $start->format('Y-m-d'), $end->format('Y-m-d'), $weekdays);
    }

    public function copyWeek(string $sourceWeek, string $targetWeek): array
    {
        $source = $this->requireDate($sourceWeek, 'source week');
        $target = $this->requireDate($targetWeek, 'target week');
        if ((int)$source->format('N') !== 1 || (int)$target->format('N') !== 1) {
            throw new InvalidArgumentException('Tuần nguồn và tuần đích phải bắt đầu vào thứ Hai.');
        }
        if ($source->modify('+7 days')->format('Y-m-d') !== $target->format('Y-m-d')) {
            throw new InvalidArgumentException('Tuần đích phải là tuần liền sau tuần nguồn.');
        }
        return $this->dao->copyWeek($source->format('Y-m-d'), $target->format('Y-m-d'));
    }

    public function updateAssignmentShift(int $assignmentId, int $shiftId): void
    {
        $this->requirePositiveId($assignmentId, 'assignment');
        $this->requirePositiveId($shiftId, 'shift');
        $this->dao->updateAssignmentShift($assignmentId, $shiftId);
    }

    public function unassignAssignment(int $assignmentId): array
    {
        $this->requirePositiveId($assignmentId, 'assignment');
        return $this->dao->unassignAssignment($assignmentId);
    }

    public function getWorkSessionMergeGapMinutes(): int
    {
        return $this->dao->getWorkSessionMergeGapMinutes();
    }

    public function saveWorkSessionMergeGapMinutes(int $minutes): void
    {
        if ($minutes < 0 || $minutes > 1440) throw new InvalidArgumentException('Khoảng cách gộp phải từ 0 đến 1440 phút.');
        $this->dao->saveWorkSessionMergeGapMinutes($minutes);
    }

    public function createShift(string $name,string $startTime,string $endTime,string $shiftType='THUONG'):bool
    {
        [$name,$startTime,$endTime,$shiftType]=$this->validateShift($name,$startTime,$endTime,$shiftType);
        return $this->dao->createShift($name,$startTime,$endTime,$shiftType);
    }

    public function updateShift(int $shiftId,string $name,string $startTime,string $endTime,string $shiftType='THUONG'):string
    {
        $this->requirePositiveId($shiftId, 'shift');
        [$name,$startTime,$endTime,$shiftType]=$this->validateShift($name,$startTime,$endTime,$shiftType);
        return $this->dao->updateShift($shiftId,$name,$startTime,$endTime,$shiftType);
    }

    public function deleteShift(int $shiftId): string
    {
        $this->requirePositiveId($shiftId, 'shift');
        return $this->dao->deleteShift($shiftId);
    }

    public function enableShift(int $shiftId): bool
    {
        $this->requirePositiveId($shiftId, 'shift');
        return $this->dao->enableShift($shiftId);
    }

    public function disableShift(int $shiftId): bool
    {
        $this->requirePositiveId($shiftId, 'shift');
        return $this->dao->disableShift($shiftId);
    }

    private function validateShift(string $name,string $startTime,string $endTime,string $shiftType='THUONG'):array
    {
        $name = trim($name);
        $length = preg_match_all('/./us', $name);
        if ($name === '' || $length === false || $length > 100) {
            throw new InvalidArgumentException('Tên ca phải có từ 1 đến 100 ký tự hợp lệ.');
        }
        $start = $this->parseTime($startTime);
        $end = $this->parseTime($endTime);
        $shiftType=strtoupper(trim($shiftType));
        if(!in_array($shiftType,['THUONG','TANG_CA'],true))throw new InvalidArgumentException('Loại ca không hợp lệ.');
        if ($end == $start) {
            throw new InvalidArgumentException('Giờ bắt đầu và kết thúc không được trùng nhau.');
        }
        return [$name, $start->format('H:i:s'), $end->format('H:i:s'), $shiftType];
    }

    private function parseTime(string $value): DateTimeImmutable
    {
        foreach (['!H:i:s', '!H:i'] as $format) {
            $parsed = DateTimeImmutable::createFromFormat($format, trim($value));
            $errors = DateTimeImmutable::getLastErrors();
            if ($parsed !== false && ($errors === false || ($errors['warning_count'] === 0 && $errors['error_count'] === 0))) {
                return $parsed;
            }
        }
        throw new InvalidArgumentException('Giờ ca làm việc không hợp lệ.');
    }

    private function normalizeIds(array $ids, string $kind): array
    {
        if ($ids === []) {
            throw new InvalidArgumentException('Vui lòng chọn ít nhất một nhân viên.');
        }
        $normalized = [];
        foreach ($ids as $id) {
            if (filter_var($id, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]) === false) {
                throw new InvalidArgumentException('Danh sách ' . $kind . ' chứa mã không hợp lệ.');
            }
            $normalized[] = (int)$id;
        }
        $normalized = array_values(array_unique($normalized));
        sort($normalized);
        return $normalized;
    }

    private function requirePositiveId(int $id, string $kind): void
    {
        if ($id < 1) {
            throw new InvalidArgumentException('Mã ' . $kind . ' phải là số nguyên dương.');
        }
    }

    private function requireDate(string $value, string $field): DateTimeImmutable
    {
        $date = DateTimeImmutable::createFromFormat('!Y-m-d', $value);
        $errors = DateTimeImmutable::getLastErrors();
        if ($date === false || $date->format('Y-m-d') !== $value
            || ($errors !== false && ($errors['warning_count'] > 0 || $errors['error_count'] > 0))) {
            throw new InvalidArgumentException('Ngày ' . $field . ' không hợp lệ.');
        }
        return $date;
    }
}
