<?php
declare(strict_types=1);

require_once __DIR__ . '/../Security/LocalRequestGuard.php';

/**
 * Duplicate-face decision for the active 512D embedding model.
 *
 * A production threshold is deliberately not inferred from the recognition
 * threshold. It must be calibrated for max-over-5x5 cosine comparisons and
 * explicitly validated for the same model and aggregation.
 *
 * Required settings: AI1_DUPLICATE_FACE_THRESHOLD,
 * AI1_DUPLICATE_FACE_THRESHOLD_VALIDATED=1,
 * AI1_DUPLICATE_FACE_MODEL (buffalo_l or buffalo_l_finetuned),
 * AI1_DUPLICATE_FACE_AGGREGATION=max_5x5_cosine, and a matching calibration
 * report produced from independent sessions for that exact model.
 */
final class FaceDuplicateChecker
{
    private const MIN_CALIBRATION_IDENTITIES = 10;
    // DigiFace MAX 5x5 candidate locked on 2026-12-15 before independent Test.
    // Experimental hard stop only: scores below it are not automatically cleared.
    private const FINE_TUNED_TRIAL_DUPLICATE_HARD_BLOCK_SCORE = 0.5297914417241079;
    private const MIN_GENUINE_PAIRS = 30;
    private const MIN_IMPOSTOR_PAIRS = 100;

    private ?float $threshold;
    private bool $thresholdValidated;
    private string $modelName;
    private string $aggregation;
    private ?array $calibrationReport;
    private string $calibrationReportError;

    /**
     * The temporary save bypass is available only for an explicitly enabled
     * development/demo process serving a loopback request. It never changes
     * evaluate() results, so CHECK_UNAVAILABLE cannot become a fake CLEAR.
     */
    public static function isLocalDemoBypassEnabled(?array $server = null): bool
    {
        $server ??= $_SERVER;
        if (LocalRequestGuard::isProxied($server)) {
            return false;
        }
        $environment = strtolower(trim((string)(getenv('APP_ENV') ?: '')));
        if (!in_array($environment, ['local', 'development', 'dev'], true)
            || getenv('AI1_DEMO_ALLOW_UNCHECKED_ENROLLMENT') !== '1') {
            return false;
        }

        $hostHeader = trim((string)($server['HTTP_HOST'] ?? ''));
        $host = parse_url('http://' . $hostHeader, PHP_URL_HOST);
        $host = strtolower(trim(is_string($host) ? $host : '', '[]'));
        $remoteAddress = trim((string)($server['REMOTE_ADDR'] ?? ''));
        $isLoopback = $remoteAddress === '::1'
            || (filter_var($remoteAddress, FILTER_VALIDATE_IP, FILTER_FLAG_IPV4) !== false
                && str_starts_with($remoteAddress, '127.'));

        return $isLoopback && in_array($host, ['localhost', '127.0.0.1', '::1'], true);
    }

    /** Only an unavailable, uncalibrated threshold may be bypassed for a confirmed local demo save. */
    public static function isDemoBypassableUnavailable(array $result): bool
    {
        return ($result['status'] ?? null) === 'CHECK_UNAVAILABLE'
            && ($result['reason'] ?? null) === 'THRESHOLD_NOT_CALIBRATED';
    }

    /** Explicit local-clone policy; it never changes other deployments. */
    private static function localDuplicateWarningEnabled(): bool
    {
        return getenv('AI1_LOCAL_DUPLICATE_WARNING_ONLY') === '1'
            && getenv('APP_ENV') === 'local'
            && getenv('MARIADB_HOST') === '127.0.0.1'
            && getenv('MARIADB_DATABASE') === 'doan_chamcong_ai_finetuned_test'
            && LocalRequestGuard::isDirectLoopback();
    }

    /** True only for a real comparison that requires an explicit Admin decision. */
    public static function isAdminReviewRequired(array $result): bool
    {
        $candidateId = filter_var($result['candidate_id'] ?? null, FILTER_VALIDATE_INT);
        $similarity = $result['similarity'] ?? null;
        return ($result['status'] ?? null) === 'REVIEW_REQUIRED'
            && ($result['manual_review_available'] ?? false) === true
            && in_array((string)($result['reason'] ?? ''), [
                'THRESHOLD_NOT_CALIBRATED',
                'CALIBRATION_REPORT_MISSING',
                'CALIBRATION_DATA_INSUFFICIENT',
                'CALIBRATION_TARGETS_NOT_MET',
                'LOCAL_DUPLICATE_THRESHOLD_EXCEEDED',
            ], true)
            && is_int($candidateId) && $candidateId > 0
            && is_numeric($similarity) && is_finite((float)$similarity)
            && (float)$similarity >= -1.0 && (float)$similarity <= 1.0;
    }

    /** Bind Admin approval to the exact fresh gallery result shown in the session. */
    public static function reviewMatches(array $approved, array $current): bool
    {
        $approvedSimilarity = $approved['similarity'] ?? null;
        $currentSimilarity = $current['similarity'] ?? null;
        return self::isAdminReviewRequired($current)
            && (int)($approved['candidate_id'] ?? 0) === (int)$current['candidate_id']
            && (string)($approved['reason'] ?? '') === (string)$current['reason']
            && is_numeric($approvedSimilarity) && is_finite((float)$approvedSimilarity)
            && is_numeric($currentSimilarity)
            && abs((float)$approvedSimilarity - (float)$currentSimilarity) <= 1e-9;
    }

    public function __construct(
        ?float $threshold = null,
        ?bool $thresholdValidated = null,
        ?string $modelName = null,
        ?string $aggregation = null,
        ?array $calibrationReport = null
    ) {
        $environmentThreshold = getenv('AI1_DUPLICATE_FACE_THRESHOLD');
        $this->threshold = $threshold ?? (
            $environmentThreshold !== false && is_numeric($environmentThreshold)
                ? (float)$environmentThreshold
                : null
        );
        $this->thresholdValidated = $thresholdValidated
            ?? getenv('AI1_DUPLICATE_FACE_THRESHOLD_VALIDATED') === '1';
        $activeProfile = strtolower(trim((string)(getenv('FACE_MODEL') ?: 'finetuned')));
        $profileModel = match ($activeProfile) {
            'finetuned' => 'buffalo_l_finetuned',
            'original' => 'buffalo_l',
            default => '',
        };
        $this->modelName = $modelName ?? (getenv('AI1_DUPLICATE_FACE_MODEL') ?: $profileModel);
        $this->aggregation = $aggregation ?? (getenv('AI1_DUPLICATE_FACE_AGGREGATION') ?: 'max_5x5_cosine');
        if ($calibrationReport !== null) {
            $this->calibrationReport = $calibrationReport;
            $this->calibrationReportError = '';
        } else {
            [$this->calibrationReport, $this->calibrationReportError] = $this->loadCalibrationReport();
        }
    }

    /**
     * Compare all five new pose samples with every stored sample of each other
     * employee. The employee score is max cosine over the 5 x gallery-samples
     * pairs, matching the current multi-sample MAX shape.
     */
    public function evaluate(int $employeeId, array $samples, array $galleryRows): array
    {
        try {
            if ($employeeId < 1 || count($samples) !== 5) {
                return $this->unavailable('INVALID_NEW_SAMPLES');
            }
            $newVectors = [];
            foreach ($samples as $sample) {
                $newVectors[] = $this->decodeNormalizedVector($sample['vector'] ?? null);
            }

            $groups = [];
            foreach ($galleryRows as $row) {
                $otherEmployeeId = filter_var($row['MaNV'] ?? null, FILTER_VALIDATE_INT);
                if (!is_int($otherEmployeeId) || $otherEmployeeId < 1) {
                    return $this->unavailable('INVALID_GALLERY_IDENTITY');
                }
                if ($otherEmployeeId === $employeeId) {
                    continue;
                }
                if ((int)($row['SoChieu'] ?? 0) !== 512) {
                    return $this->unavailable('INVALID_GALLERY_DIMENSION');
                }
                $vector = $this->decodeNormalizedVector($row['VectorData'] ?? null);
                $groups[$otherEmployeeId]['name'] = (string)($row['HoTen'] ?? '');
                $groups[$otherEmployeeId]['vectors'][] = $vector;
            }

            if ($groups === []) {
                return [
                    'status' => 'CLEAR',
                    'code' => 'NO_OTHER_FACE_SAMPLES',
                    'reason' => '',
                    'message' => 'Không có mẫu khuôn mặt của nhân viên khác để đối chiếu.',
                    'candidate_id' => null,
                    'candidate_name' => null,
                    'similarity' => null,
                    'threshold' => null,
                ];
            }

            foreach ($groups as $group) {
                if (count($group['vectors']) !== 5) {
                    return $this->unavailable('INCOMPLETE_GALLERY');
                }
            }
            $configurationError = $this->thresholdConfigurationError();
            $best = null;
            foreach ($groups as $otherEmployeeId => $group) {
                $employeeScore = -INF;
                foreach ($newVectors as $newVector) {
                    foreach ($group['vectors'] as $storedVector) {
                        $score = $this->cosine($newVector, $storedVector);
                        if ($score > $employeeScore) {
                            $employeeScore = $score;
                        }
                    }
                }
                if ($best === null || $employeeScore > $best['similarity']) {
                    $best = [
                        'candidate_id' => (int)$otherEmployeeId,
                        'candidate_name' => $group['name'],
                        'similarity' => $employeeScore,
                    ];
                }
            }

            if ($best === null) {
                return $this->unavailable('GALLERY_EMPTY');
            }
            if (self::localDuplicateWarningEnabled()
                && $this->modelName === 'buffalo_l_finetuned'
                && $this->aggregation === 'max_5x5_cosine') {
                $threshold = self::FINE_TUNED_TRIAL_DUPLICATE_HARD_BLOCK_SCORE;
                if ($best['similarity'] < $threshold) {
                    return [
                        'status' => 'CLEAR', 'code' => 'BELOW_LOCAL_DUPLICATE_THRESHOLD',
                        'reason' => '', 'message' => '', 'candidate_id' => null,
                        'candidate_name' => null, 'similarity' => null, 'threshold' => $threshold,
                        'threshold_calibrated' => false, 'manual_review_available' => false,
                    ];
                }
                return [
                    'status' => 'REVIEW_REQUIRED', 'code' => 'LOCAL_DUPLICATE_WARNING',
                    'reason' => 'LOCAL_DUPLICATE_THRESHOLD_EXCEEDED',
                    'message' => 'Có khả năng trùng khuôn mặt. Quản trị viên có thể xác nhận lưu.',
                    ...$best, 'threshold' => $threshold, 'threshold_calibrated' => false,
                    'manual_review_available' => true,
                    'model' => $this->modelName, 'aggregation' => $this->aggregation,
                ];
            }
            if ($this->modelName === 'buffalo_l_finetuned'
                && $this->aggregation === 'max_5x5_cosine'
                && $best['similarity'] >= self::FINE_TUNED_TRIAL_DUPLICATE_HARD_BLOCK_SCORE) {
                return [
                    'status' => 'SUSPECTED_DUPLICATE',
                    'code' => 'EXPERIMENTAL_DUPLICATE_HARD_BLOCK',
                    'reason' => 'DIGIFACE_TRIAL_THRESHOLD',
                    'message' => 'Điểm tương đồng đạt ngưỡng chặn trùng thử nghiệm; không thể lưu sang mã nhân viên khác.',
                    'candidate_id' => $best['candidate_id'],
                    'candidate_name' => $best['candidate_name'],
                    'similarity' => (float)$best['similarity'],
                    'threshold' => self::FINE_TUNED_TRIAL_DUPLICATE_HARD_BLOCK_SCORE,
                    'threshold_source' => 'digiface_max_5x5_validation_20261215',
                    'threshold_calibrated' => false,
                    'manual_review_available' => false,
                    'model' => $this->modelName,
                    'aggregation' => $this->aggregation,
                ];
            }
            if ($configurationError !== null) {
                if ($this->supportsManualReview($configurationError)) {
                    return [
                        'status' => 'REVIEW_REQUIRED',
                        'code' => 'ADMIN_REVIEW_REQUIRED',
                        'reason' => $configurationError,
                        'message' => 'Đã so sánh với gallery; cần Admin xem kết quả vì chưa đủ hiệu chuẩn ngưỡng.',
                        'candidate_id' => $best['candidate_id'],
                        'candidate_name' => $best['candidate_name'],
                        'similarity' => (float)$best['similarity'],
                        'threshold' => null,
                        'manual_review_available' => true,
                        'model' => $this->modelName,
                        'aggregation' => $this->aggregation,
                    ];
                }
                return $this->unavailable($configurationError);
            }
            if ($best['similarity'] >= $this->threshold) {
                return [
                    'status' => 'SUSPECTED_DUPLICATE',
                    'code' => 'SIMILARITY_OVER_VALIDATED_THRESHOLD',
                    'reason' => '',
                    'message' => 'Khuôn mặt có khả năng trùng với nhân viên khác.',
                    'candidate_id' => $best['candidate_id'],
                    'candidate_name' => $best['candidate_name'],
                    'similarity' => (float)$best['similarity'],
                    'threshold' => $this->threshold,
                ];
            }

            return [
                'status' => 'CLEAR',
                'code' => 'BELOW_VALIDATED_THRESHOLD',
                'reason' => '',
                'message' => 'Không phát hiện bằng chứng trùng theo ngưỡng đã hiệu chỉnh.',
                'candidate_id' => null,
                'candidate_name' => null,
                'similarity' => (float)$best['similarity'],
                'threshold' => $this->threshold,
            ];
        } catch (Throwable $exception) {
            return $this->unavailable('INVALID_OR_UNREADABLE_EMBEDDING');
        }
    }

    public function unavailable(string $reason): array
    {
        return [
            'status' => 'CHECK_UNAVAILABLE',
            'code' => 'DUPLICATE_CHECK_UNAVAILABLE',
            'reason' => $reason,
            'message' => 'Chưa thể kiểm tra trùng khuôn mặt. Vui lòng thử lại.',
            'candidate_id' => null,
            'candidate_name' => null,
            'similarity' => null,
            'threshold' => null,
            'manual_review_available' => false,
        ];
    }

    private function supportsManualReview(string $reason): bool
    {
        return in_array($reason, [
            'THRESHOLD_NOT_CALIBRATED',
            'CALIBRATION_REPORT_MISSING',
            'CALIBRATION_DATA_INSUFFICIENT',
            'CALIBRATION_TARGETS_NOT_MET',
        ], true)
            && in_array($this->modelName, ['buffalo_l', 'buffalo_l_finetuned'], true)
            && $this->aggregation === 'max_5x5_cosine';
    }

    private function thresholdConfigurationError(): ?string
    {
        if ($this->threshold === null) {
            return 'THRESHOLD_NOT_CALIBRATED';
        }
        if (!is_finite($this->threshold) || $this->threshold < 0.0 || $this->threshold > 1.0) {
            return 'THRESHOLD_INVALID';
        }
        if (!$this->thresholdValidated) {
            return 'THRESHOLD_NOT_CALIBRATED';
        }
        if (!in_array($this->modelName, ['buffalo_l', 'buffalo_l_finetuned'], true)) {
            return 'MODEL_MISMATCH';
        }
        if ($this->aggregation !== 'max_5x5_cosine') {
            return 'AGGREGATION_MISMATCH';
        }
        if ($this->calibrationReport === null) {
            return $this->calibrationReportError ?: 'CALIBRATION_REPORT_MISSING';
        }

        $report = $this->calibrationReport;
        if (($report['validated'] ?? false) !== true
            || ($report['model'] ?? null) !== $this->modelName
            || ($report['aggregation'] ?? null) !== 'max_5x5_cosine'
            || (int)($report['version'] ?? 0) !== 1) {
            return 'CALIBRATION_REPORT_INVALID';
        }
        $reportThreshold = $report['threshold'] ?? null;
        if (!is_numeric($reportThreshold) || !is_finite((float)$reportThreshold)
            || abs((float)$reportThreshold - $this->threshold) > 1e-9) {
            return 'CALIBRATION_CONFIG_MISMATCH';
        }

        $counts = $report['sample_counts'] ?? [];
        if (!is_array($counts)) {
            return 'CALIBRATION_REPORT_INVALID';
        }
        $identityCount = (int)($counts['identity_count'] ?? 0);
        $sessionCount = (int)($counts['session_count'] ?? 0);
        $imageCount = (int)($counts['image_count'] ?? 0);
        $genuinePairCount = (int)($counts['genuine_pair_count'] ?? 0);
        $impostorPairCount = (int)($counts['impostor_pair_count'] ?? 0);
        if ($identityCount < self::MIN_CALIBRATION_IDENTITIES
            || $sessionCount < $identityCount * 2
            || $imageCount !== $sessionCount * 5
            || $genuinePairCount < self::MIN_GENUINE_PAIRS
            || $impostorPairCount < self::MIN_IMPOSTOR_PAIRS) {
            return 'CALIBRATION_DATA_INSUFFICIENT';
        }

        $targets = $report['targets'] ?? [];
        $metrics = $report['metrics'] ?? [];
        $targetFmr = $targets['max_fmr'] ?? null;
        $targetFnmr = $targets['max_fnmr'] ?? null;
        $fmr = $metrics['fmr'] ?? null;
        $fnmr = $metrics['fnmr'] ?? null;
        foreach ([$targetFmr, $targetFnmr, $fmr, $fnmr] as $rate) {
            if (!is_numeric($rate) || !is_finite((float)$rate)
                || (float)$rate < 0.0 || (float)$rate > 1.0) {
                return 'CALIBRATION_REPORT_INVALID';
            }
        }
        if ((int)($metrics['genuine_pair_count'] ?? -1) !== (int)$counts['genuine_pair_count']
            || (int)($metrics['impostor_pair_count'] ?? -1) !== (int)$counts['impostor_pair_count']
            || !is_numeric($metrics['false_match_count'] ?? null)
            || !is_numeric($metrics['false_non_match_count'] ?? null)
            || (int)$metrics['false_match_count'] < 0
            || (int)$metrics['false_match_count'] > $impostorPairCount
            || (int)$metrics['false_non_match_count'] < 0
            || (int)$metrics['false_non_match_count'] > $genuinePairCount
            || abs((float)$fmr - (int)$metrics['false_match_count'] / $impostorPairCount) > 1e-9
            || abs((float)$fnmr - (int)$metrics['false_non_match_count'] / $genuinePairCount) > 1e-9
            || !is_string($report['dataset_sha256'] ?? null)
            || !preg_match('/^[a-f0-9]{64}$/D', $report['dataset_sha256'])) {
            return 'CALIBRATION_REPORT_INVALID';
        }
        if ((float)$fmr > (float)$targetFmr || (float)$fnmr > (float)$targetFnmr) {
            return 'CALIBRATION_TARGETS_NOT_MET';
        }

        return null;
    }

    /** @return array{0:?array,1:string} */
    private function loadCalibrationReport(): array
    {
        $configuredPath = getenv('AI1_DUPLICATE_FACE_CALIBRATION_REPORT');
        if ($configuredPath === false || trim($configuredPath) === '') {
            return [null, 'CALIBRATION_REPORT_MISSING'];
        }
        $path = trim($configuredPath);
        if (!preg_match('/^(?:[A-Za-z]:[\\\\\/]|\\\\\\\\|\/)/', $path)) {
            $path = dirname(__DIR__) . DIRECTORY_SEPARATOR . $path;
        }
        if (!is_file($path) || !is_readable($path)) {
            return [null, 'CALIBRATION_REPORT_MISSING'];
        }
        $decoded = json_decode((string)file_get_contents($path), true);
        if (!is_array($decoded)) {
            return [null, 'CALIBRATION_REPORT_INVALID'];
        }

        return [$decoded, ''];
    }

    private function decodeNormalizedVector(mixed $bytes): array
    {
        if (!is_string($bytes) || strlen($bytes) !== 2048) {
            throw new InvalidArgumentException('Invalid 512D float32 embedding.');
        }
        $values = unpack('g*', $bytes);
        if (!is_array($values) || count($values) !== 512) {
            throw new InvalidArgumentException('Invalid 512D float32 embedding.');
        }
        $normSquared = 0.0;
        foreach ($values as $value) {
            if (!is_finite((float)$value)) {
                throw new InvalidArgumentException('Embedding contains non-finite values.');
            }
            $normSquared += (float)$value * (float)$value;
        }
        $norm = sqrt($normSquared);
        if (!is_finite($norm) || $norm <= 1e-12) {
            throw new InvalidArgumentException('Embedding norm is invalid.');
        }

        return array_map(static fn(float|int $value): float => (float)$value / $norm, array_values($values));
    }

    private function cosine(array $left, array $right): float
    {
        $similarity = 0.0;
        foreach ($left as $index => $value) {
            $similarity += $value * $right[$index];
        }

        return max(-1.0, min(1.0, $similarity));
    }
}

final class FaceDuplicateCheckException extends RuntimeException
{
    private array $check;

    public function __construct(array $check)
    {
        $this->check = $check;
        parent::__construct((string)($check['message'] ?? 'Không thể kiểm tra trùng khuôn mặt.'));
    }

    public function checkResult(): array
    {
        return $this->check;
    }
}
