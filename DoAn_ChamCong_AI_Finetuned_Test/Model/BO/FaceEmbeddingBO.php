<?php
declare(strict_types=1);
require_once __DIR__ . '/DataBO.php';
require_once __DIR__ . '/../DAO/FaceEmbeddingDAO.php';
require_once __DIR__ . '/../FaceEmbeddingModel.php';

/** Enrollment business boundary; persistence keeps the transactional gallery replacement. */
final class FaceEmbeddingBO extends DataBO
{
    private const POSES = ['frontal', 'left', 'right', 'up', 'down'];
    protected static function daoClass(): string { return FaceEmbeddingDAO::class; }

    public function replaceByEmployee(
        int $employeeId,
        array $samples,
        string $expectedRevision,
        ?array &$saveContext = null,
        bool $demoUnverifiedConfirmed = false,
        ?array $approvedManualReview = null
    ): array {
        if ($employeeId < 1) {
            throw new InvalidArgumentException('Mã nhân viên phải là số nguyên dương.');
        }
        if (count($samples) !== count(self::POSES)) {
            throw new InvalidArgumentException('Cần đủ chính xác 5 mẫu khuôn mặt.');
        }
        $samples = array_values($samples);
        foreach (self::POSES as $index => $pose) {
            $sample = $samples[$index] ?? null;
            if (!is_array($sample) || ($sample['pose'] ?? null) !== $pose
                || !is_string($sample['image'] ?? null) || ($sample['image'] ?? '') === ''
                || !is_string($sample['vector'] ?? null) || strlen($sample['vector']) !== 2048) {
                throw new InvalidArgumentException('Mỗi mẫu phải có đúng tư thế, ảnh và embedding 512D tương ứng.');
            }
            $mime = (new finfo(FILEINFO_MIME_TYPE))->buffer($sample['image']);
            if (!in_array($mime, ['image/jpeg', 'image/png'], true)
                || getimagesizefromstring($sample['image']) === false
                || strlen($sample['image']) > 5 * 1024 * 1024) {
                throw new InvalidArgumentException('Ảnh enrollment phải là JPEG/PNG hợp lệ và không vượt quá 5 MB.');
            }
        }
        $vectors = [];
        foreach ($samples as $sample) {
            $vector = unpack('g*', $sample['vector']);
            if (!is_array($vector) || count($vector) !== 512) {
                throw new InvalidArgumentException('Embedding phải có đúng 512 giá trị float32.');
            }
            $normSquared = 0.0;
            foreach ($vector as $value) {
                if (!is_finite((float)$value)) {
                    throw new InvalidArgumentException('Embedding có giá trị không hữu hạn.');
                }
                $normSquared += (float)$value * (float)$value;
            }
            $norm = sqrt($normSquared);
            if (!is_finite($norm) || $norm <= 1e-12) {
                throw new InvalidArgumentException('Embedding có chuẩn L2 không hợp lệ.');
            }
            $vectors[] = array_map(static fn($value): float => (float)$value / $norm, $vector);
        }
        foreach (array_slice($vectors, 1) as $vector) {
            $similarity = 0.0;
            foreach ($vectors[0] as $index => $value) {
                $similarity += $value * $vector[$index];
            }
            if (!is_finite($similarity) || $similarity < 0.45) {
                throw new InvalidArgumentException('Các mẫu 5 góc không cùng một danh tính.');
            }
        }
        if (!preg_match('/^[a-f0-9]{64}$/D', $expectedRevision)) {
            throw new InvalidArgumentException('Phiên bản gallery không hợp lệ; hãy tải lại enrollment.');
        }
        return $this->dao->replaceByEmployee(
            $employeeId,
            $samples,
            $expectedRevision,
            $saveContext,
            $demoUnverifiedConfirmed,
            $approvedManualReview
        );
    }
}
