<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/OperationalLogger.php';

require_once __DIR__ . '/../Service/AiClient.php';
require_once __DIR__ . '/../Model/BO/DeviceIntegrationTestBO.php';
require_once __DIR__ . '/../Model/Storage/CameraTestImageStore.php';
require_once __DIR__ . '/../Model/BO/HealthBO.php';
require_once __DIR__ . '/../Model/BO/FaceEmbeddingBO.php';
require_once __DIR__ . '/../Model/Database/Database.php';
require_once __DIR__ . '/../Service/CameraFrameClient.php';
require_once __DIR__ . '/../Service/IoTHealthSessionStore.php';

final class DeviceApiController
{
    private const MAX_IMAGE_BYTES = 2 * 1024 * 1024;

    /** Public connectivity probe for devices such as ESP32-CAM. */
    public function ping(): void
    {
        http_response_code(200);
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: no-store');
        echo json_encode(
            ['ok' => true, 'message' => 'Server connected'],
            JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE
        );
        exit;
    }

    /** Receive one raw JPEG solely for ESP32-CAM connectivity testing. */
    public function cameraTestUpload(): void
    {
        $this->requireDeviceToken();
        $image = $this->readValidatedJpeg();

        $images = new CameraTestImageStore();
        try {
            $filename = $images->save($image);
        } catch (RuntimeException $exception) {
            $this->jsonResponse(['ok' => false, 'message' => $exception->getMessage()], 500);
        }

        try {
            // A camera connectivity sample is not attendance evidence and must
            // never be attributed to a real employee.
            $testId = (new DeviceIntegrationTestBO())->saveCameraTest(null, $filename, $image);
        } catch (Throwable $exception) {
            $images->remove($filename);
            error_log('Device camera-test database write failed: ' . $exception->getMessage());
            $this->jsonResponse(['ok' => false, 'message' => 'Cannot save camera test data.', 'db_saved' => false], 503);
        }

        $this->jsonResponse([
            'ok' => true,
            'message' => 'Camera test saved',
            'ma_test' => $testId,
            'loai_du_lieu' => 'CAMERA',
            'ma_nv' => null,
            'bytes' => strlen($image),
            'db_saved' => true,
        ]);
    }

    /** Send a device JPEG to the loopback AI recognition service without recording attendance. */
    public function faceTest(): void
    {
        $this->requireDeviceToken();
        $image = $this->readValidatedJpeg();

        try {
            $result = (new AiClient())->recognizeJpeg($image);
        } catch (Throwable $exception) {
            error_log('Device face-test AI request failed: ' . $exception->getMessage());
            $this->jsonResponse(['ok' => false, 'message' => 'Face recognition service is unavailable.'], 503);
        }

        if (($result['reason'] ?? null) === 'THREE_FRESH_SNAPSHOTS_REQUIRED') {
            $this->jsonResponse([
                'ok' => false,
                'recognized' => false,
                'reason' => 'THREE_FRESH_SNAPSHOTS_REQUIRED',
                'message' => 'Ảnh tĩnh chỉ dùng kiểm tra truyền ảnh; nhận diện cần ba snapshot mới từ camera chung.',
            ], 409);
        }

        if (($result['success'] ?? false) !== true) {
            $this->jsonResponse(['ok' => false, 'message' => 'Face recognition service could not process the image.'], 503);
        }

        if (($result['recognized'] ?? false) === true) {
            $employeeId = filter_var($result['ma_nv'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
            $confidence = $result['confidence'] ?? null;
            if ($employeeId === false || !is_numeric($confidence)) {
                $this->jsonResponse(['ok' => false, 'message' => 'Face recognition service returned an invalid match.'], 503);
            }
            $this->jsonResponse([
                'ok' => true,
                'recognized' => true,
                'ma_nv' => (int)$employeeId,
                'confidence' => (float)$confidence,
            ]);
        }

        $reason = match ($result['reason'] ?? null) {
            'NO_FACE' => 'KHONG_CO_KHUON_MAT',
            'MULTIPLE_FACES' => 'NHIEU_KHUON_MAT',
            default => 'KHONG_NHAN_DIEN',
        };
        $this->jsonResponse(['ok' => true, 'recognized' => false, 'reason' => $reason]);
    }

    /** Start a health measurement only after AI1 completes Fine-tuned recognition. */
    public function iotStart(): void
    {
        $deviceFingerprint = $this->requireDeviceToken();
        if (!$this->isJsonContentType()) {
            $this->jsonResponse(['ok' => false, 'code' => 'JSON_REQUIRED', 'message' => 'Content-Type phải là application/json.'], 415);
        }
        try {
            $payload = json_decode((string)file_get_contents('php://input'), false, 16, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            $this->jsonResponse(['ok' => false, 'code' => 'INVALID_JSON', 'message' => 'JSON không hợp lệ.'], 400);
        }
        if (!$payload instanceof stdClass) {
            $this->jsonResponse(['ok' => false, 'code' => 'INVALID_PAYLOAD', 'message' => 'Dữ liệu phải là một đối tượng JSON.'], 400);
        }
        foreach (['ma_nv', 'MaNV', 'employee_id', 'employeeId'] as $field) {
            if (property_exists($payload, $field)) {
                $this->jsonResponse(['ok' => false, 'code' => 'CLIENT_IDENTITY_FORBIDDEN', 'message' => 'Danh tính phải do AI nhận diện từ camera.'], 422);
            }
        }

        $triggerId = bin2hex(random_bytes(8));
        try {
            Database::assertFineTunedCloneConnection();
            $this->writeKioskTouchState([
                'active' => true,
                'trigger_id' => $triggerId,
                'state' => 'RECOGNIZING',
                'triggered_at' => time(),
            ]);
            $ai = new AiClient();
            $health = $ai->health();
            if (($health['success'] ?? false) !== true || empty($health['model_ready'])
                || ($health['model'] ?? '') !== 'buffalo_l_finetuned'
                || ($health['model_sha256'] ?? '') !== '38bcf8038914effe0b6172012d5d76dbf183c5c5025edac0ee7656cdec1e1373'
                || empty($health['threshold_configuration_valid'])
                || (int)($health['embedding_dimensions'] ?? 0) !== 512) {
                $this->writeKioskTouchState(null);
                $this->jsonResponse(['ok' => false, 'code' => 'AI_PROFILE_NOT_READY', 'message' => 'AI Fine-tuned chưa sẵn sàng.'], 503);
            }
            if (empty($health['gallery_ready'])) {
                $gallery = (new FaceEmbeddingBO())->findAllForInternalGallery();
                if ($gallery === []) {
                    $this->writeKioskTouchState(null);
                    $this->jsonResponse(['ok' => false, 'code' => 'GALLERY_EMPTY', 'message' => 'Gallery Fine-tuned đang trống.'], 503);
                }
                $sync = $ai->syncGallery($gallery);
                if (($sync['success'] ?? false) !== true
                    || (int)($sync['embedding_count'] ?? -1) !== count($gallery)
                    || (int)($sync['invalid_count'] ?? -1) !== 0) {
                    $this->writeKioskTouchState(null);
                    $this->jsonResponse(['ok' => false, 'code' => 'GALLERY_SYNC_FAILED', 'message' => 'Không thể đồng bộ gallery Fine-tuned.'], 503);
                }
            }
            // Retry briefly so a cold-start ESP32-CAM waking from Standby can deliver its first frame.
            $cameraClient = new CameraFrameClient();
            $snapshot = null;
            for ($attempt = 0; $attempt < 5; $attempt++) {
                $snapshot = $cameraClient->captureSnapshot();
                if ($snapshot !== null) break;
                if ($attempt < 4) usleep(450000);
            }
            if ($snapshot === null) {
                $this->writeKioskTouchState(null);
                $this->jsonResponse(['ok' => false, 'code' => 'CAMERA_SOURCE_UNAVAILABLE', 'message' => 'Không nhận được frame mới từ camera dùng chung.'], 503);
            }

            $started = null;
            $aiSessionId = '';
            for ($attempt = 0; $attempt < 4; $attempt++) {
                $started = $ai->startRecognitionSession();
                $aiSessionId = strtolower((string)($started['session_id'] ?? ''));
                if (($started['success'] ?? false) === true && preg_match('/^[a-f0-9]{32}$/D', $aiSessionId)) {
                    break;
                }
                if (empty($started['busy']) || $attempt >= 3) break;
                usleep(500000);
            }
            if (!is_array($started) || ($started['success'] ?? false) !== true || !preg_match('/^[a-f0-9]{32}$/D', $aiSessionId)) {
                $this->writeKioskTouchState(null);
                $this->jsonResponse(['ok' => false, 'code' => 'AI_RECOGNITION_UNAVAILABLE', 'message' => 'AI1 chưa thể bắt đầu nhận diện.'], 503);
            }
            $deadline = microtime(true) + 20.0;
            do {
                $recognition = $ai->recognitionSessionStatus($aiSessionId);
                $state = strtoupper((string)($recognition['state'] ?? ''));
                if (in_array($state, ['COMPLETED', 'ABORTED', 'FAILED'], true)) break;
                usleep(250000);
            } while (microtime(true) < $deadline);

            $terminalState = isset($recognition) ? strtoupper((string)($recognition['state'] ?? '')) : '';
            if (isset($recognition) && ($recognition['success'] ?? false) === true && $terminalState === 'ABORTED') {
                $retryReason = is_string($recognition['result']['retry_reason'] ?? null)
                    ? $recognition['result']['retry_reason']
                    : 'RETRY';
                $this->writeKioskTouchState([
                    'active' => true,
                    'trigger_id' => $triggerId,
                    'state' => 'RESULT',
                    'matched' => false,
                    'ma_nv' => null,
                    'ho_ten' => '',
                    'triggered_at' => time(),
                ]);
                $this->jsonResponse([
                    'ok' => true,
                    'matched' => false,
                    'state' => 'RETRY',
                    'reason' => $retryReason,
                    'message' => 'Chưa thấy khuôn mặt rõ nét. Vui lòng nhìn thẳng camera và thử lại.',
                ], 200);
            }
            if (!isset($recognition) || $terminalState !== 'COMPLETED'
                || ($recognition['success'] ?? false) !== true) {
                $this->writeKioskTouchState(null);
                $this->jsonResponse(['ok' => false, 'code' => 'AI_RECOGNITION_TIMEOUT', 'message' => 'AI chưa hoàn tất nhận diện trong thời gian cho phép.'], 504);
            }
            $result = $recognition['result'] ?? null;
            if (!is_array($result) || ($result['recognized'] ?? false) !== true) {
                $this->writeKioskTouchState([
                    'active' => true,
                    'trigger_id' => $triggerId,
                    'state' => 'RESULT',
                    'matched' => false,
                    'ma_nv' => null,
                    'ho_ten' => '',
                    'triggered_at' => time(),
                ]);
                $this->jsonResponse(['ok' => true, 'matched' => false, 'state' => 'UNKNOWN', 'message' => 'Không nhận diện được nhân viên đã đăng ký.'], 200);
            }
            $employeeId = $this->positiveInteger($result['ma_nv'] ?? null);
            if ($employeeId === null) {
                $this->writeKioskTouchState(null);
                $this->jsonResponse(['ok' => false, 'code' => 'AI_IDENTITY_INVALID', 'message' => 'AI trả về danh tính không hợp lệ.'], 503);
            }

            $employeeName = is_string($result['ho_ten'] ?? null) ? $result['ho_ten'] : '';
            $sessionId = (new IoTHealthSessionStore())->issue($employeeId, $deviceFingerprint);
            $this->writeKioskTouchState([
                'active' => true,
                'trigger_id' => $triggerId,
                'state' => 'RESULT',
                'matched' => true,
                'ma_nv' => $employeeId,
                'ho_ten' => $employeeName,
                'triggered_at' => time(),
            ]);
            $this->jsonResponse([
                'ok' => true,
                'matched' => true,
                'state' => 'VERIFIED',
                'session_id' => $sessionId,
                'name' => $employeeName,
                'message' => 'AI đã xác minh danh tính. Có thể gửi số đo cảm biến.',
            ], 200);
        } catch (Throwable $exception) {
            $this->writeKioskTouchState(null);
            error_log('IoT recognition start failed: ' . get_class($exception));
            $this->jsonResponse(['ok' => false, 'code' => 'IOT_RECOGNITION_UNAVAILABLE', 'message' => 'Không thể xác minh danh tính qua AI1.'], 503);
        }
    }

    /** Accept only readings bound to a server-issued recognition session. */
    public function iotBiometrics(): void
    {
        $deviceFingerprint = $this->requireDeviceToken();
        if (!$this->isJsonContentType()) {
            $this->jsonResponse(['ok' => false, 'code' => 'JSON_REQUIRED', 'message' => 'Content-Type phải là application/json.'], 415);
        }
        try {
            $payload = json_decode((string)file_get_contents('php://input'), true, 16, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            $this->jsonResponse(['ok' => false, 'code' => 'INVALID_JSON', 'message' => 'JSON không hợp lệ.'], 400);
        }
        if (!is_array($payload)) {
            $this->jsonResponse(['ok' => false, 'code' => 'INVALID_PAYLOAD', 'message' => 'Dữ liệu phải là một đối tượng JSON.'], 400);
        }
        if (isset($payload['ma_nv']) || isset($payload['MaNV']) || isset($payload['employee_id'])) {
            $this->jsonResponse(['ok' => false, 'code' => 'CLIENT_IDENTITY_FORBIDDEN', 'message' => 'Không nhận mã nhân viên từ thiết bị.'], 422);
        }

        $sessionId = is_string($payload['session_id'] ?? null) ? strtolower(trim($payload['session_id'])) : '';
        $heartRate = $this->positiveInteger($payload['bpm'] ?? $payload['nhip_tim'] ?? null);
        $spo2 = $this->decimalNumber($payload['spo2'] ?? null);
        if (!preg_match('/^[a-f0-9]{32}$/D', $sessionId) || $heartRate === null || $spo2 === null) {
            $this->jsonResponse(['ok' => false, 'code' => 'INVALID_SENSOR_FIELDS', 'message' => 'Cần session_id, nhịp tim và SpO₂ đo được.'], 422);
        }
        if ($heartRate < 20 || $heartRate > 250 || $spo2 < 70.0 || $spo2 > 100.0) {
            $this->jsonResponse(['ok' => false, 'code' => 'SENSOR_VALUE_OUT_OF_RANGE', 'message' => 'Số đo nằm ngoài khoảng hợp lệ.'], 422);
        }

        try {
            Database::assertFineTunedCloneConnection();
            $saved = (new IoTHealthSessionStore())->recordOnce(
                $sessionId,
                $deviceFingerprint,
                static fn(int $employeeId): int => (new HealthBO())->recordDeviceReading($employeeId, $heartRate, $spo2)
            );
        } catch (DomainException $exception) {
            $this->jsonResponse(['ok' => false, 'code' => 'IOT_SESSION_INVALID', 'message' => $exception->getMessage()], 403);
        } catch (InvalidArgumentException $exception) {
            $this->jsonResponse(['ok' => false, 'code' => 'SENSOR_VALUE_OUT_OF_RANGE', 'message' => $exception->getMessage()], 422);
        } catch (Throwable $exception) {
            error_log('IoT health persistence failed: ' . get_class($exception));
            $this->jsonResponse(['ok' => false, 'code' => 'HEALTH_STORAGE_UNAVAILABLE', 'message' => 'Không lưu được dữ liệu sức khỏe.'], 503);
        }

        if (empty($saved['duplicate'])) {
            OperationalLogger::record('IOT', 'INFO', 'Đã lưu số đo sức khỏe nhận từ thiết bị.');
        }
        $this->jsonResponse([
            'ok' => true,
            'code' => $saved['duplicate'] ? 'HEALTH_READING_ALREADY_SAVED' : 'HEALTH_READING_SAVED',
            'ma_sk' => $saved['reading_id'],
            'bpm' => $heartRate,
            'spo2' => $spo2,
            'action' => 'HEALTH_SAVED',
            'message' => $saved['duplicate'] ? 'Số đo này đã lưu.' : 'Đã lưu số đo sức khỏe.',
            'persisted' => true,
            'duplicate' => $saved['duplicate'],
        ], $saved['duplicate'] ? 200 : 201);
    }

    public function iotAbort(): void
    {
        $deviceFingerprint = $this->requireDeviceToken();
        if (!$this->isJsonContentType()) {
            $this->jsonResponse(['ok' => false, 'code' => 'JSON_REQUIRED', 'message' => 'Content-Type phải là application/json.'], 415);
        }
        try {
            $payload = json_decode((string)file_get_contents('php://input'), true, 16, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            $this->jsonResponse(['ok' => false, 'code' => 'INVALID_JSON', 'message' => 'JSON không hợp lệ.'], 400);
        }
        $sessionId = is_array($payload) && is_string($payload['session_id'] ?? null)
            ? strtolower(trim($payload['session_id'])) : '';
        if (!preg_match('/^[a-f0-9]{32}$/D', $sessionId)) {
            $this->jsonResponse(['ok' => false, 'code' => 'INVALID_SESSION', 'message' => 'Phiên đo không hợp lệ.'], 422);
        }
        try {
            $result = (new IoTHealthSessionStore())->abort($sessionId, $deviceFingerprint);
        } catch (Throwable $exception) {
            error_log('IoT session abort failed: ' . get_class($exception));
            $this->jsonResponse(['ok' => false, 'code' => 'IOT_SESSION_UNAVAILABLE', 'message' => 'Không hủy được phiên đo.'], 503);
        }
        if ($result['state'] === 'FORBIDDEN') {
            $this->jsonResponse(['ok' => false, 'code' => 'IOT_SESSION_FORBIDDEN', 'message' => 'Phiên đo không thuộc thiết bị này.'], 403);
        }
        if ($result['state'] === 'NOT_FOUND') {
            $this->jsonResponse(['ok' => false, 'code' => 'IOT_SESSION_NOT_FOUND', 'message' => 'Không tìm thấy phiên đo.'], 404);
        }
        if ($result['state'] === 'ALREADY_SAVED') {
            $this->jsonResponse(['ok' => true, 'code' => 'IOT_SESSION_ALREADY_SAVED', 'persisted' => true, 'ma_sk' => $result['reading_id']], 200);
        }
        $this->writeKioskTouchState(null);
        $this->jsonResponse(['ok' => true, 'code' => 'IOT_SESSION_ABORTED', 'aborted' => true], 200);
    }

    private function writeKioskTouchState(?array $state): void
    {
        $runtimeDir = dirname(__DIR__) . '/runtime';
        $path = $runtimeDir . '/kiosk_touch_trigger.json';
        if ($state === null) {
            if (is_file($path)) {
                @unlink($path);
            }
            return;
        }
        if (!is_dir($runtimeDir) && !@mkdir($runtimeDir, 0775, true) && !is_dir($runtimeDir)) {
            return;
        }
        $encoded = json_encode($state, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        if (is_string($encoded)) {
            @file_put_contents($path, $encoded, LOCK_EX);
        }
    }

    /** Legacy direct MaNV writes are disabled; use AI-bound /api/iot sessions. */
    public function receiveHealthReading(): void
    {
        $this->requireDeviceToken();
        $this->jsonResponse(['ok'=>false,'code'=>'RECOGNITION_SESSION_REQUIRED',
            'message'=>'API này không nhận MaNV trực tiếp. Dùng /api/iot/start và session_id.'],410);
    }

    /** Store one synthetic ESP8266/MAX30102 test reading only in the isolated integration-test table. */
    public function healthTest(): void
    {
        $this->requireDeviceToken();
        if (!$this->isJsonContentType()) {
            $this->jsonResponse(['ok' => false, 'message' => 'Content-Type must be application/json.'], 415);
        }

        try {
            $payload = json_decode((string)file_get_contents('php://input'), true, 16, JSON_THROW_ON_ERROR);
        } catch (JsonException) {
            $this->jsonResponse(['ok' => false, 'message' => 'Request body must be valid JSON.'], 400);
        }
        if (!is_array($payload)) {
            $this->jsonResponse(['ok' => false, 'message' => 'Request body must be a JSON object.'], 400);
        }
        foreach (['ma_nv', 'nhip_tim', 'spo2'] as $field) {
            if (!array_key_exists($field, $payload)) {
                $this->jsonResponse(['ok' => false, 'message' => "Missing required field: {$field}."], 400);
            }
        }

        $employeeId = $this->positiveInteger($payload['ma_nv']);
        if ($employeeId === null) {
            $this->jsonResponse(['ok' => false, 'message' => 'ma_nv must be a positive integer.'], 422);
        }
        $heartRate = $this->positiveInteger($payload['nhip_tim']);
        if ($heartRate === null || $heartRate < 20 || $heartRate > 250) {
            $this->jsonResponse(['ok' => false, 'message' => 'nhip_tim must be an integer from 20 to 250.'], 422);
        }
        $spo2 = $this->decimalNumber($payload['spo2']);
        if ($spo2 === null || $spo2 < 0 || $spo2 > 100) {
            $this->jsonResponse(['ok' => false, 'message' => 'spo2 must be a number from 0 to 100.'], 422);
        }

        try {
            $testId = (new DeviceIntegrationTestBO())->saveHealthTest($employeeId, $heartRate, $spo2);
        } catch (Throwable $exception) {
            error_log('Device health-test write failed: ' . $exception->getMessage());
            $this->jsonResponse(['ok' => false, 'message' => 'Cannot save health data.'], 503);
        }

        $this->jsonResponse([
            'ok' => true,
            'message' => 'Health test saved',
            'ma_test' => $testId,
            'loai_du_lieu' => 'HEALTH',
            'ma_nv' => $employeeId,
            'nhip_tim' => $heartRate,
            'spo2' => $spo2,
            'db_saved' => true,
        ]);
    }

    /** Send the most recently received ESP32-CAM test image. */
    public function latestCameraTestImage(): void
    {
        $this->requireDeviceToken();
        try {
            $image = (new CameraTestImageStore())->latest();
        } catch (RuntimeException) {
            $this->jsonResponse(['ok' => false, 'message' => 'Latest test image is unavailable.'], 500);
        }
        if ($image === null) {
            $this->jsonResponse(['ok' => false, 'message' => 'No test image has been received.'], 404);
        }

        if (!is_string($image) || !$this->isValidJpeg($image)) {
            $this->jsonResponse(['ok' => false, 'message' => 'Latest test image is unavailable.'], 500);
        }

        http_response_code(200);
        header('Content-Type: image/jpeg');
        header('Content-Length: ' . strlen($image));
        header('Cache-Control: no-store');
        header('X-Content-Type-Options: nosniff');
        echo $image;
        exit;
    }

    /** Send the newest camera-test JPEG stored in the integration-test database. */
    public function latestCameraTestImageFromDatabase(): void
    {
        $this->requireDeviceToken();
        try {
            $record = (new DeviceIntegrationTestBO())->getLatestCamera();
        } catch (Throwable $exception) {
            error_log('Device camera-test latest-db read failed: ' . $exception->getMessage());
            $this->jsonResponse(['ok' => false, 'message' => 'Cannot read camera test data.'], 503);
        }
        if ($record === null || !is_string($record['Anh'] ?? null) || !$this->isValidJpeg($record['Anh'])) {
            $this->jsonResponse(['ok' => false, 'message' => 'No valid camera test image has been saved.'], 404);
        }

        $image = $record['Anh'];
        http_response_code(200);
        header('Content-Type: image/jpeg');
        header('Content-Length: ' . strlen($image));
        header('Cache-Control: no-store');
        header('X-Content-Type-Options: nosniff');
        echo $image;
        exit;
    }

    /** Send one camera-test JPEG selected by its DeviceIntegrationTest primary key. */
    public function cameraTestImageById(): void
    {
        $this->requireDeviceToken();
        $testId = $this->positiveInteger($_GET['id'] ?? null);
        if ($testId === null) {
            $this->jsonResponse(['ok' => false, 'message' => 'Invalid id'], 400);
        }

        try {
            $record = (new DeviceIntegrationTestBO())->getCameraById($testId);
        } catch (Throwable $exception) {
            error_log('Device camera-test image-by-id read failed: ' . $exception->getMessage());
            $this->jsonResponse(['ok' => false, 'message' => 'Camera image not found'], 404);
        }
        if ($record === null || !is_string($record['Anh'] ?? null)) {
            $this->jsonResponse(['ok' => false, 'message' => 'Camera image not found'], 404);
        }

        $image = $record['Anh'];
        http_response_code(200);
        header('Content-Type: image/jpeg');
        header('Content-Length: ' . strlen($image));
        header('Cache-Control: no-store');
        header('X-Content-Type-Options: nosniff');
        echo $image;
        exit;
    }

    /** Return integration-test metadata only; image bytes are never placed in JSON. */
    public function integrationTestIndex(): void
    {
        $this->requireDeviceToken();
        try {
            $records = (new DeviceIntegrationTestBO())->getLatestRecords();
        } catch (Throwable $exception) {
            error_log('Device integration-test listing failed: ' . $exception->getMessage());
            $this->jsonResponse(['ok' => false, 'message' => 'Cannot read integration test data.'], 503);
        }

        $this->jsonResponse($records);
    }

    /** Require a provisioned per-installation device secret for all private device APIs. */
    private function requireDeviceToken(): string
    {
        $this->requireLocalDeviceNetwork();
        $expected = trim((string)(getenv('DEVICE_API_TOKEN') ?: ''));
        if (strlen($expected) < 32) {
            $this->jsonResponse(['ok' => false, 'code' => 'DEVICE_API_NOT_CONFIGURED', 'message' => 'API thiết bị chưa được cấp thông tin xác thực.'], 503);
        }
        $provided = trim((string)($_SERVER['HTTP_X_DEVICE_TOKEN'] ?? ''));
        if ($provided === '') {
            $authorization = trim((string)($_SERVER['HTTP_AUTHORIZATION'] ?? ''));
            if (preg_match('/^Bearer\s+(.+)$/i', $authorization, $matches)) $provided = trim($matches[1]);
        }
        if ($provided === '' || !hash_equals($expected, $provided)) {
            $this->jsonResponse(['ok' => false, 'code' => 'DEVICE_AUTH_REQUIRED', 'message' => 'Thiết bị chưa được xác thực.'], 401);
        }
        return hash('sha256', $provided);
    }

    /** Hardware APIs are local-only; reject requests proxied through Cloudflare. */
    private function requireLocalDeviceNetwork(): void
    {
        if (!empty($_SERVER['HTTP_CF_RAY']) || !empty($_SERVER['HTTP_CF_CONNECTING_IP'])
            || !empty($_SERVER['HTTP_CF_VISITOR']) || !empty($_SERVER['HTTP_CF_WORKER'])) {
            $this->jsonResponse(['ok'=>false,'code'=>'DEVICE_API_LOCAL_ONLY','message'=>'API thiết bị chỉ dùng trong mạng nội bộ.'],403);
        }
        if (!$this->isPrivateOrLoopbackAddress(trim((string)($_SERVER['REMOTE_ADDR'] ?? '')))) {
            $this->jsonResponse(['ok'=>false,'code'=>'DEVICE_API_LOCAL_ONLY','message'=>'API thiết bị chỉ dùng trong mạng nội bộ.'],403);
        }
    }

    private function isPrivateOrLoopbackAddress(string $address): bool
    {
        $packed=@inet_pton($address);
        if (!is_string($packed)) return false;
        if (strlen($packed)===4) {
            $o=array_values(unpack('C4',$packed)); [$a,$b]=$o;
            return $a===10 || ($a===172 && $b>=16 && $b<=31) || ($a===192 && $b===168) || $a===127 || ($a===169 && $b===254);
        }
        if (strlen($packed)===16) {
            if ($packed===str_repeat("\0",15)."\x01") return true;
            $a=ord($packed[0]); $b=ord($packed[1]);
            return ($a & 0xfe)===0xfc || ($a===0xfe && ($b & 0xc0)===0x80);
        }
        return false;
    }

    private function isJpegContentType(): bool
    {
        $contentType = strtolower(trim(explode(';', (string)($_SERVER['CONTENT_TYPE'] ?? ''))[0]));

        return $contentType === 'image/jpeg';
    }

    private function isJsonContentType(): bool
    {
        $contentType = strtolower(trim(explode(';', (string)($_SERVER['CONTENT_TYPE'] ?? ''))[0]));

        return $contentType === 'application/json';
    }

    private function positiveInteger(mixed $value): ?int
    {
        if (is_int($value)) {
            return $value > 0 ? $value : null;
        }
        if (!is_string($value) || !preg_match('/^[1-9][0-9]*$/', $value)) {
            return null;
        }
        $parsed = filter_var($value, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);

        return is_int($parsed) ? $parsed : null;
    }

    private function decimalNumber(mixed $value): ?float
    {
        if (!is_int($value) && !is_float($value) && !is_string($value)) {
            return null;
        }
        if (is_string($value) && !preg_match('/^[+-]?(?:\d+\.?\d*|\.\d+)$/', $value)) {
            return null;
        }
        $parsed = (float)$value;

        return is_finite($parsed) ? $parsed : null;
    }

    private function readValidatedJpeg(): string
    {
        if (!$this->isJpegContentType()) {
            $this->jsonResponse(['ok' => false, 'message' => 'Content-Type must be image/jpeg.'], 415);
        }

        $image = file_get_contents('php://input', false, null, 0, self::MAX_IMAGE_BYTES + 1);
        if (!is_string($image) || $image === '') {
            $this->jsonResponse(['ok' => false, 'message' => 'JPEG body is required.'], 400);
        }
        if (strlen($image) > self::MAX_IMAGE_BYTES) {
            $this->jsonResponse(['ok' => false, 'message' => 'JPEG must not exceed 2 MB.'], 413);
        }
        if (!$this->isValidJpeg($image)) {
            $this->jsonResponse(['ok' => false, 'message' => 'Request body is not a valid JPEG image.'], 422);
        }

        return $image;
    }

    private function isValidJpeg(string $image): bool
    {
        $info = @getimagesizefromstring($image);

        return (new finfo(FILEINFO_MIME_TYPE))->buffer($image) === 'image/jpeg'
            && is_array($info)
            && ($info['mime'] ?? '') === 'image/jpeg';
    }

    private function jsonResponse(array $payload, int $status = 200): void
    {
        http_response_code($status);
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: no-store');
        echo json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
        exit;
    }
}
