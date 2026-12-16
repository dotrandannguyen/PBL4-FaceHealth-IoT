<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/FaceDuplicateChecker.php';

function assertDuplicateCheck(bool $condition, string $message): void
{
    if (!$condition) {
        throw new RuntimeException($message);
    }
}

function duplicateVector(float $angle): string
{
    $values = array_fill(0, 512, 0.0);
    $values[0] = cos($angle);
    $values[1] = sin($angle);
    return pack('g*', ...$values);
}

function duplicateSamples(float $angle): array
{
    $image = base64_decode(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aPZsAAAAASUVORK5CYII=',
        true
    );
    $poses = ['frontal', 'left', 'right', 'up', 'down'];
    $samples = [];
    foreach ($poses as $pose) {
        $samples[] = ['pose' => $pose, 'vector' => duplicateVector($angle), 'image' => $image];
    }
    return $samples;
}

function duplicateRows(int $employeeId, float $angle, int $count = 5): array
{
    $rows = [];
    for ($index = 1; $index <= $count; $index++) {
        $rows[] = [
            'MaNV' => $employeeId,
            'MaEmbedding' => ($employeeId * 100) + $index,
            'SoChieu' => 512,
            'VectorData' => duplicateVector($angle),
            'HoTen' => 'Nhân viên ' . $employeeId,
        ];
    }
    return $rows;
}

function validCalibrationReport(float $threshold, string $model = 'buffalo_l'): array
{
    return [
        'version' => 1,
        'validated' => true,
        'model' => $model,
        'aggregation' => 'max_5x5_cosine',
        'threshold' => $threshold,
        'targets' => ['max_fmr' => 0.05, 'max_fnmr' => 0.10],
        'sample_counts' => [
            'identity_count' => 10, 'session_count' => 20, 'image_count' => 100,
            'genuine_pair_count' => 30, 'impostor_pair_count' => 100,
        ],
        'metrics' => [
            'fmr' => 0.0, 'fnmr' => 0.0, 'false_match_count' => 0,
            'false_non_match_count' => 0, 'genuine_pair_count' => 30,
            'impostor_pair_count' => 100,
        ],
        'dataset_sha256' => str_repeat('a', 64),
    ];
}

$samples = duplicateSamples(0.0);
putenv('AI1_DUPLICATE_FACE_THRESHOLD');
putenv('AI1_DUPLICATE_FACE_THRESHOLD_VALIDATED=0');
$unconfigured = new FaceDuplicateChecker(null, false, 'buffalo_l_finetuned', 'max_5x5_cosine');
$empty = $unconfigured->evaluate(2, $samples, []);
assertDuplicateCheck($empty['status'] === 'CLEAR', 'An empty other-employee gallery should be clear.');

$checker = new FaceDuplicateChecker(
    0.95, true, 'buffalo_l', 'max_5x5_cosine', validCalibrationReport(0.95)
);
$differentEmployee = $checker->evaluate(2, $samples, duplicateRows(1, 0.45));
assertDuplicateCheck($differentEmployee['status'] === 'CLEAR', 'A new face below the calibrated threshold should be clear.');

$sameAsNv001 = $checker->evaluate(22, $samples, duplicateRows(1, 0.0));
assertDuplicateCheck($sameAsNv001['status'] === 'SUSPECTED_DUPLICATE', 'An identical face under a different ID should be suspected.');
assertDuplicateCheck($sameAsNv001['candidate_id'] === 1, 'The suspected employee ID should be returned to the Admin flow.');

$fineTunedChecker = new FaceDuplicateChecker(
    0.95, true, 'buffalo_l_finetuned', 'max_5x5_cosine', validCalibrationReport(0.95, 'buffalo_l_finetuned')
);
$fineTunedDuplicate = $fineTunedChecker->evaluate(22, $samples, duplicateRows(1, 0.0));
assertDuplicateCheck(
    $fineTunedDuplicate['status'] === 'SUSPECTED_DUPLICATE',
    'Fine-tuned gallery matching requires its own matching validated calibration report.'
);
$fineTunedMismatch = (new FaceDuplicateChecker(
    0.95, true, 'buffalo_l_finetuned', 'max_5x5_cosine', validCalibrationReport(0.95, 'buffalo_l')
))->evaluate(22, duplicateSamples(0.0), duplicateRows(1, acos(0.45)));
assertDuplicateCheck(
    $fineTunedMismatch['status'] === 'CHECK_UNAVAILABLE'
        && $fineTunedMismatch['reason'] === 'CALIBRATION_REPORT_INVALID',
    'A Buffalo-L calibration must never be accepted for Fine-tuned embeddings.'
);

$selfReenrollment = $unconfigured->evaluate(1, $samples, duplicateRows(1, 0.0));
assertDuplicateCheck($selfReenrollment['status'] === 'CLEAR', 'Re-enrollment must exclude the same employee.');

$highSimilarityButBelowLimit = (new FaceDuplicateChecker(
    0.995, true, 'buffalo_l', 'max_5x5_cosine', validCalibrationReport(0.995)
))
    ->evaluate(2, $samples, duplicateRows(1, 0.15));
assertDuplicateCheck(
    $highSimilarityButBelowLimit['status'] === 'CLEAR',
    'A relatively high score below the configured threshold must not be declared a duplicate.'
);

$noThreshold = $unconfigured->evaluate(22, $samples, duplicateRows(1, 0.0));
assertDuplicateCheck($noThreshold['status'] === 'SUSPECTED_DUPLICATE', 'The known same-person score must be hard-blocked even without Admin confirmation override.');
assertDuplicateCheck($noThreshold['code'] === 'EXPERIMENTAL_DUPLICATE_HARD_BLOCK', 'The block must use the experimental Fine-tuned duplicate guard.');
assertDuplicateCheck($noThreshold['threshold'] === 0.5297914417241079, 'The guard must use the exact threshold locked before Test.');
assertDuplicateCheck(!FaceDuplicateChecker::isAdminReviewRequired($noThreshold), 'A hard-blocked duplicate must never be Admin-overridable.');
assertDuplicateCheck(!FaceDuplicateChecker::reviewMatches([
    'reason' => 'THRESHOLD_NOT_CALIBRATED', 'candidate_id' => 1, 'similarity' => 1.0,
], $noThreshold), 'Manual review approval must not override a hard duplicate block.');

$observedBoundary = $unconfigured->evaluate(
    22,
    duplicateSamples(0.0),
    duplicateRows(1, acos(0.6891))
);
assertDuplicateCheck($observedBoundary['status'] === 'SUSPECTED_DUPLICATE', 'The reported cosine 0.6891 must be blocked.');
assertDuplicateCheck(abs($observedBoundary['similarity'] - 0.6891) < 1e-6, 'The boundary test must reproduce the reported cosine.');

$aboveTrial = $unconfigured->evaluate(22, $samples, duplicateRows(1, acos(0.52980)));
$belowTrial = $unconfigured->evaluate(22, $samples, duplicateRows(1, acos(0.52978)));
assertDuplicateCheck($aboveTrial['status'] === 'SUSPECTED_DUPLICATE', 'A score just above the trial threshold must be blocked.');
assertDuplicateCheck(($aboveTrial['threshold_calibrated'] ?? null) === false, 'A synthetic trial must not mark the threshold production validated.');
assertDuplicateCheck(!FaceDuplicateChecker::isDemoBypassableUnavailable($aboveTrial), 'The hard block cannot be bypassed.');
assertDuplicateCheck($belowTrial['status'] === 'REVIEW_REQUIRED', 'A score just below the trial threshold still needs Admin review.');

$differentFace = $unconfigured->evaluate(
    22,
    duplicateSamples(0.0),
    duplicateRows(1, acos(0.45))
);
assertDuplicateCheck($differentFace['status'] === 'REVIEW_REQUIRED', 'A lower uncalibrated score must require manual review, not be auto-accepted.');
assertDuplicateCheck(abs($differentFace['similarity'] - 0.45) < 1e-6, 'Manual review must display the real cosine score.');
assertDuplicateCheck(FaceDuplicateChecker::isAdminReviewRequired($differentFace), 'An uncertain non-blocked result must be reviewable by Admin.');
assertDuplicateCheck(FaceDuplicateChecker::reviewMatches([
    'reason' => $differentFace['reason'], 'candidate_id' => 1, 'similarity' => $differentFace['similarity'],
], $differentFace), 'Admin review must bind to the exact candidate and score.');
$missingReport = (new FaceDuplicateChecker(0.95, true, 'buffalo_l', 'max_5x5_cosine'))
    ->evaluate(22, $samples, duplicateRows(1, 0.0));
assertDuplicateCheck(
    $missingReport['status'] === 'REVIEW_REQUIRED'
        && $missingReport['reason'] === 'CALIBRATION_REPORT_MISSING',
    'A missing report must show the real comparison and require Admin review.'
);
$insufficientReport = validCalibrationReport(0.95);
$insufficientReport['sample_counts']['identity_count'] = 2;
$insufficient = (new FaceDuplicateChecker(
    0.95, true, 'buffalo_l', 'max_5x5_cosine', $insufficientReport
))->evaluate(22, $samples, duplicateRows(1, 0.0));
assertDuplicateCheck(
    $insufficient['status'] === 'REVIEW_REQUIRED'
        && $insufficient['reason'] === 'CALIBRATION_DATA_INSUFFICIENT',
    'Insufficient calibration data must allow only a visible Admin review decision.'
);

$partialGallery = $checker->evaluate(22, $samples, duplicateRows(1, 0.0, 2));
assertDuplicateCheck($partialGallery['status'] === 'CHECK_UNAVAILABLE', 'A partial employee gallery must fail closed.');

$unvalidatedThreshold = (new FaceDuplicateChecker(
    0.95, false, 'buffalo_l', 'max_5x5_cosine', validCalibrationReport(0.95)
))->evaluate(22, $samples, duplicateRows(1, 0.0));
assertDuplicateCheck(
    $unvalidatedThreshold['status'] === 'REVIEW_REQUIRED'
        && $unvalidatedThreshold['reason'] === 'THRESHOLD_NOT_CALIBRATED',
    'An unvalidated threshold must expose the comparison for Admin review.'
);
assertDuplicateCheck(
    !FaceDuplicateChecker::isDemoBypassableUnavailable($noThreshold),
    'Admin review must remain separate from the local demo bypass.'
);
assertDuplicateCheck(
    FaceDuplicateChecker::isDemoBypassableUnavailable([
        'status' => 'CHECK_UNAVAILABLE', 'reason' => 'THRESHOLD_NOT_CALIBRATED',
    ]),
    'The legacy demo bypass remains limited to explicit threshold-not-calibrated status.'
);
assertDuplicateCheck(
    !FaceDuplicateChecker::isDemoBypassableUnavailable([
        'status' => 'CHECK_UNAVAILABLE', 'reason' => 'THRESHOLD_MISSING',
    ]) && !FaceDuplicateChecker::isDemoBypassableUnavailable([
        'status' => 'CHECK_UNAVAILABLE', 'reason' => 'CALIBRATION_REPORT_MISSING',
    ]),
    'Legacy or other unavailable reasons must not be bypassable.'
);

$invalidGallery = duplicateRows(1, 0.0);
$invalidGallery[2]['VectorData'] = str_repeat("\0", 32);
assertDuplicateCheck(
    $checker->evaluate(22, $samples, $invalidGallery)['status'] === 'CHECK_UNAVAILABLE',
    'An invalid stored vector must fail closed.'
);

$invalidNew = $samples;
$invalidNew[4]['vector'] = str_repeat("\0", 32);
assertDuplicateCheck(
    $checker->evaluate(22, $invalidNew, duplicateRows(1, 0.0))['status'] === 'CHECK_UNAVAILABLE',
    'An invalid new vector must fail closed.'
);

echo "Face duplicate checker PASS\n";
