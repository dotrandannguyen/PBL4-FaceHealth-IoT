<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/ScanHistoryDAO.php';
require_once __DIR__ . '/../ScanHistoryModel.php';
final class ScanHistoryBO extends DataBO
{
    private const REASONS = ['KHONG_NHAN_DIEN', 'NHIEU_KHUON_MAT', 'KHONG_CO_PHAN_CA', 'CA_DA_KET_THUC', 'DA_HOAN_THANH'];
    protected static function daoClass(): string { return ScanHistoryDAO::class; }

    /** Business validation is performed here; DAO repeats persistence guards and checks FK existence. */
    public function create(array $scan): int
    {
        $this->validateScan($scan);
        return $this->dao->create($scan);
    }

    public function createUnlessRecentDuplicate(array $scan): ?int
    {
        $this->validateScan($scan);
        return $this->dao->createUnlessRecentDuplicate($scan);
    }

    private function validateScan(array $scan): void
    {
        $reason = $scan['LyDo'] ?? null;
        if (!is_string($reason) || !in_array($reason, self::REASONS, true)) {
            throw new InvalidArgumentException('Lý do quét không hợp lệ.');
        }
        $employeeId = $scan['MaNV'] ?? null;
        if (in_array($reason, ['KHONG_NHAN_DIEN', 'NHIEU_KHUON_MAT'], true) && $employeeId !== null) {
            throw new InvalidArgumentException('Lý do này không được gắn với một nhân viên cụ thể.');
        }
        if (in_array($reason, ['KHONG_CO_PHAN_CA', 'CA_DA_KET_THUC', 'DA_HOAN_THANH'], true) && $employeeId === null) {
            throw new InvalidArgumentException('Lý do này yêu cầu nhân viên đã được nhận diện.');
        }
        if ($reason === 'NHIEU_KHUON_MAT' && isset($scan['SoKhuonMat']) && (int)$scan['SoKhuonMat'] < 2) {
            throw new InvalidArgumentException('Lý do nhiều khuôn mặt yêu cầu ít nhất 2 khuôn mặt.');
        }
        foreach (['MaNV', 'MaTB', 'MaCa'] as $field) {
            $id = $scan[$field] ?? null;
            if ($id !== null && (!is_int($id) || $id < 1)) {
                throw new InvalidArgumentException($field . ' không hợp lệ.');
            }
        }
        $image = $scan['AnhQuet'] ?? null;
        if (!is_string($image) || $image === '') {
            throw new InvalidArgumentException('Ảnh quét không được để trống.');
        }
        $mime = (new finfo(FILEINFO_MIME_TYPE))->buffer($image);
        $imageInfo = @getimagesizefromstring($image);
        if ($mime !== 'image/jpeg' || !is_array($imageInfo) || ($imageInfo['mime'] ?? '') !== 'image/jpeg') {
            throw new InvalidArgumentException('Ảnh quét phải là JPEG hợp lệ.');
        }
        $faceCount = $scan['SoKhuonMat'] ?? null;
        if ($faceCount !== null && (!is_int($faceCount) || $faceCount < 0 || $faceCount > 255)) {
            throw new InvalidArgumentException('Số khuôn mặt không hợp lệ.');
        }
        $confidence = $scan['DoTinCay'] ?? null;
        if ($confidence !== null && (!is_numeric($confidence) || !is_finite((float)$confidence) || (float)$confidence < 0 || (float)$confidence > 1)) {
            throw new InvalidArgumentException('Độ tin cậy phải nằm trong khoảng 0 đến 1.');
        }
        $detail = $scan['ChiTiet'] ?? null;
        if ($detail !== null && (!is_string($detail) || mb_strlen($detail, 'UTF-8') > 255)) {
            throw new InvalidArgumentException('Chi tiết không được vượt quá 255 ký tự.');
        }
        if (isset($scan['ThoiGianQuet'])) {
            try { new DateTimeImmutable((string)$scan['ThoiGianQuet']); }
            catch (Throwable) { throw new InvalidArgumentException('Thời gian quét không hợp lệ.'); }
        }
    }
}

