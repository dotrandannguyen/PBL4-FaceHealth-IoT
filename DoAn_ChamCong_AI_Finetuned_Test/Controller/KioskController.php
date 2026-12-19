<?php
declare(strict_types=1);

require_once __DIR__ . '/../Service/OperationalLogger.php';

require_once __DIR__ . '/../Model/BO/DeviceBO.php';
require_once __DIR__ . '/../Model/BO/EmployeeBO.php';
require_once __DIR__ . '/../Model/DeviceModel.php';
require_once __DIR__ . '/../Service/AttendanceCameraBinding.php';
require_once __DIR__ . '/../Security/CsrfToken.php';
require_once __DIR__ . '/../Security/LocalRequestGuard.php';
require_once __DIR__ . '/../Service/KioskAttendanceService.php';
require_once __DIR__ . '/../Service/KioskModelPolicy.php';
require_once __DIR__ . '/../Service/CameraFrameClient.php';
require_once __DIR__ . '/../Model/Database/Database.php';
require_once __DIR__ . '/../Model/BO/FaceEmbeddingBO.php';
require_once __DIR__ . '/../Model/FaceEmbeddingModel.php';
require_once __DIR__ . '/AuthController.php';

final class KioskController
{
    private const RECOGNITION_SESSION_KEY = 'kiosk_recognition_sessions';

    private DeviceBO $devices;
    private EmployeeBO $employees;
    private KioskAttendanceService $attendance;
    private AiClient $ai;
    private FaceEmbeddingBO $faceEmbeddings;

    public function __construct(
        DeviceBO|DeviceModel|null $devices = null,
        ?KioskAttendanceService $attendance = null,
        FaceEmbeddingBO|FaceEmbeddingModel|null $faceEmbeddings = null,
        ?EmployeeBO $employees = null
    )
    {
        $this->devices = $devices instanceof DeviceBO ? $devices : new DeviceBO($devices);
        $this->attendance = $attendance ?? new KioskAttendanceService();
        $this->employees = $employees ?? new EmployeeBO();
        $this->ai = new AiClient();
        $this->faceEmbeddings = $faceEmbeddings instanceof FaceEmbeddingBO ? $faceEmbeddings : new FaceEmbeddingBO($faceEmbeddings);
    }

    /** Start a kiosk-owned AI session and bind its opaque ID to this admin session. */
    public function startRecognition(): void
    {
        $this->requireKioskAccess();
        if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
            $this->jsonResponse(['success' => false, 'message' => 'Chỉ chấp nhận POST.'], 405);
        }
        if (!CsrfToken::isValid()) {
            $this->jsonResponse(['success' => false, 'message' => 'Phiên đã hết hạn. Tải lại màn hình chấm công.'], 400);
        }

        // Do not create an attendance session while the shared camera owner has
        // no fresh JPEG. This checks the existing Flask singleton only.
        if ((new CameraFrameClient())->captureSnapshotWithWarmup(8, 450000) === null) {
            $this->jsonResponse([
                'success' => false,
                'code' => 'CAMERA_SOURCE_UNAVAILABLE',
                'message' => 'Camera offline: không nhận được frame từ app.py tại 127.0.0.1:5100. Chấm công đã tạm dừng.',
            ], 503);
        }

        try {
            $health = $this->ai->health();
        } catch (Throwable $exception) {
            error_log('Attendance terminal AI1 health request failed: ' . $exception->getMessage());
            $this->jsonResponse([
                'success' => false,
                'code' => 'AI1_UNAVAILABLE',
                'message' => 'Không kết nối được AI1 tại 127.0.0.1:5101. Hãy chạy python ai_service.py.',
            ], 503);
        }

        if (($health['success'] ?? false) !== true) {
            $this->jsonResponse([
                'success' => false,
                'code' => 'AI1_UNAVAILABLE',
                'message' => 'AI1 không trả về trạng thái hợp lệ.',
            ], 503);
        }
        if (empty($health['model_ready'])) {
            $this->jsonResponse([
                'success' => false,
                'code' => 'AI1_PREPARING',
                'message' => 'AI1 đang khởi tạo model ArcFace đang chọn. Vui lòng chờ rồi thử lại.',
            ], 503);
        }
        if (($health['model'] ?? '') !== 'buffalo_l_finetuned'
            || ($health['model_sha256'] ?? '') !== '38bcf8038914effe0b6172012d5d76dbf183c5c5025edac0ee7656cdec1e1373'
            || empty($health['threshold_configuration_valid'])
            || (int)($health['embedding_dimensions'] ?? 0) !== 512) {
            $this->jsonResponse(['success' => false, 'code' => 'AI1_PROFILE_MISMATCH', 'message' => 'Model nhận diện hiện tại không khớp hồ sơ Fine-tuned đã cấu hình.'], 503);
        }

        if (empty($health['gallery_ready'])) {
            try {
                $galleryRows = $this->faceEmbeddings->findAllForInternalGallery();
                $sync = $this->ai->syncGallery($galleryRows);
            } catch (Throwable $exception) {
                error_log('Attendance terminal gallery sync failed: ' . $exception->getMessage());
                $this->jsonResponse([
                    'success' => false,
                    'code' => 'AI1_GALLERY_UNAVAILABLE',
                    'message' => 'Không thể tải Gallery Fine-tuned từ database clone để đồng bộ AI1.',
                ], 503);
            }
            if (($sync['success'] ?? false) !== true
                || (int)($sync['embedding_count'] ?? -1) !== count($galleryRows)
                || (int)($sync['invalid_count'] ?? -1) !== 0) {
                $this->jsonResponse([
                    'success' => false,
                    'code' => 'AI1_GALLERY_UNAVAILABLE',
                    'message' => 'AI1 chưa xác nhận được Gallery mới nhất. Chấm công đang tạm dừng.',
                ], 503);
            }
        }

        try {
            $result = $this->ai->startRecognitionSession();
        } catch (Throwable $exception) {
            error_log('Attendance terminal could not start recognition: ' . $exception->getMessage());
            $this->jsonResponse([
                'success' => false,
                'code' => 'AI1_UNAVAILABLE',
                'message' => 'Không kết nối được AI1 tại 127.0.0.1:5101. Hãy kiểm tra dịch vụ AI1.',
            ], 503);
        }
        $sessionId = strtolower((string)($result['session_id'] ?? ''));
        if (($result['success'] ?? false) !== true || !preg_match('/^[a-f0-9]{32}$/D', $sessionId)) {
            $busy = !empty($result['busy']);
            $preparing = ($result['code'] ?? '') === 'GALLERY_UNAVAILABLE';
            $status = $busy ? 409 : 503;
            $this->jsonResponse([
                'success' => false,
                'code' => $busy ? 'AI1_BUSY' : ($preparing ? 'AI1_PREPARING' : 'AI1_UNAVAILABLE'),
                'busy' => $busy,
                'message' => $busy
                    ? 'Đang có một lượt quét khác. Vui lòng chờ.'
                    : ($preparing
                        ? 'AI1 đang đồng bộ Gallery. Vui lòng đợi trong giây lát.'
                        : 'AI1 chưa sẵn sàng tại 127.0.0.1:5101. Kiểm tra ai_service.py và model ArcFace đang chọn.'),
            ], $status);
        }

        $issued = $_SESSION[self::RECOGNITION_SESSION_KEY] ?? [];
        if (!is_array($issued)) {
            $issued = [];
        }
        $this->pruneIssuedSessions($issued);
        $issued[$sessionId] = time();
        $_SESSION[self::RECOGNITION_SESSION_KEY] = $issued;
        $this->jsonResponse([
            'success' => true,
            'session_id' => $sessionId,
            'state' => $result['state'] ?? 'CAPTURING',
        ], 202);
    }

    /** Render a separate, admin-authorized attendance terminal without admin navigation. */
    public function index(): void
    {
        $this->requireKioskAccess();
        $autoPilot = $this->autoPilotEnabled();
        $touchToWake = getenv('KIOSK_TOUCH_TO_WAKE') === '1';

        $device = null;
        $deviceError = null;
        try {
            $configured = $this->devices->findAll();
            $boundDeviceId = AttendanceCameraBinding::deviceId($configured);
            $requestedId = trim((string)($_GET['device_id'] ?? ''));
            if ($requestedId !== '') {
                $deviceId = filter_var($requestedId, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
                if (!is_int($deviceId)) {
                    $deviceError = 'Thiết bị chấm công không hợp lệ.';
                } elseif ($boundDeviceId === null) {
                    $deviceError = 'Camera hiện tại chưa được gán duy nhất cho một thiết bị chấm công.';
                } elseif ($deviceId !== $boundDeviceId) {
                    $deviceError = 'Thiết bị này chưa được gán với nguồn camera AI1 hiện tại.';
                } else {
                    $device = $this->devices->findById($deviceId);
                    if ($device === null) {
                        $deviceError = 'Không tìm thấy thiết bị chấm công.';
                    }
                }
            } elseif ($boundDeviceId === null) {
                if ($configured === []) {
                    $deviceError = 'Chưa có thiết bị chấm công được khai báo.';
                } else {
                    $deviceError = 'Camera hiện tại chưa được gán duy nhất cho một thiết bị chấm công.';
                }
            } else {
                $device = $this->devices->findById($boundDeviceId);
            }
        } catch (Throwable $exception) {
            error_log('Attendance terminal device lookup failed: ' . $exception->getMessage());
            $deviceError = 'Không thể kết nối cơ sở dữ liệu để xác định thiết bị.';
        }

        header('Cache-Control: private, no-store');
        header('X-Frame-Options: DENY');
        $pageTitle = 'Màn hình chấm công';
        $deviceId = $device === null ? null : (int)$device['MaTB'];
        $deviceLabel = $device === null
            ? ''
            : 'TB' . str_pad((string)$deviceId, 3, '0', STR_PAD_LEFT);
        $csrfToken = CsrfToken::token();
        require __DIR__ . '/../View/attendance/kiosk.php';
    }

    /** Report whether ESP8266 MAX30102 has an active finger touch or recognition result (TTL 15s). */
    public function touchStatus(): void
    {
        $this->requireKioskAccess();
        $path = dirname(__DIR__) . '/runtime/kiosk_touch_trigger.json';
        if (!is_file($path)) {
            $this->jsonResponse(['success' => true, 'active' => false], 200);
        }
        $raw = @file_get_contents($path);
        $data = is_string($raw) ? json_decode($raw, true) : null;
        if (!is_array($data) || empty($data['active'])) {
            $this->jsonResponse(['success' => true, 'active' => false], 200);
        }
        $triggeredAt = isset($data['triggered_at']) ? (int)$data['triggered_at'] : 0;
        $age = time() - $triggeredAt;
        $ttl = in_array((string)($data['state'] ?? ''), ['RECOGNIZING', 'RESULT'], true) ? 25 : 15;
        if ($age < 0 || $age > $ttl) {
            @unlink($path);
            $this->jsonResponse(['success' => true, 'active' => false], 200);
        }
        $this->jsonResponse([
            'success' => true,
            'active' => true,
            'trigger_id' => (string)($data['trigger_id'] ?? ''),
            'state' => (string)($data['state'] ?? 'RECOGNIZING'),
            'matched' => ($data['matched'] ?? false) === true,
            'ma_nv' => isset($data['ma_nv']) && is_int($data['ma_nv']) ? $data['ma_nv'] : null,
            'ho_ten' => isset($data['ma_nv']) && is_int($data['ma_nv']) && $data['ma_nv'] > 0
                ? ($this->currentEmployeeName($data['ma_nv']) ?? '') : '',
            'bpm' => isset($data['bpm']) && is_int($data['bpm']) ? $data['bpm'] : null,
            'spo2' => isset($data['spo2']) && is_numeric($data['spo2']) ? (float)$data['spo2'] : null,
            'health_status' => is_string($data['health_status'] ?? null) ? $data['health_status'] : '',
            'vitals_warning' => is_bool($data['vitals_warning'] ?? null) ? $data['vitals_warning'] : null,
            'fatigue_status' => is_string($data['fatigue_status'] ?? null) ? $data['fatigue_status'] : '',
            'fatigue_label' => is_string($data['fatigue_label'] ?? null) ? $data['fatigue_label'] : '',
            'attendance_action' => is_string($data['attendance_action'] ?? null) ? $data['attendance_action'] : '',
            'attendance_message' => is_string($data['attendance_message'] ?? null) ? $data['attendance_message'] : '',
            'shift_name' => is_string($data['shift_name'] ?? null) ? $data['shift_name'] : '',
            'age_seconds' => $age,
        ], 200);
    }

    /** Local kiosk camera proxy; does not expose the admin camera API to guests. */
    public function cameraFrame(): void
    {
        $this->requireKioskAccess();
        if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'GET') $this->jsonResponse(['success' => false, 'message' => 'Chỉ chấp nhận GET.'], 405);
        // A video-preview GET must not lock out the guidance request.
        if (session_status() === PHP_SESSION_ACTIVE) {
            session_write_close();
        }
        $jpeg = (new CameraFrameClient())->captureJpeg();
        if (!is_string($jpeg) || strlen($jpeg) < 4 || substr($jpeg, 0, 2) !== "\xFF\xD8") {
            $this->jsonResponse(['success' => false, 'code' => 'CAMERA_SOURCE_UNAVAILABLE', 'message' => 'Camera chưa gửi được hình ảnh hợp lệ.'], 503);
        }
        header('Content-Type: image/jpeg');
        header('Cache-Control: no-store, private');
        header('X-Content-Type-Options: nosniff');
        echo $jpeg;
    }

    /** Return only the AI result for a server-issued recognition session. */
    public function recognitionStatus(): void
    {
        $this->requireKioskAccess();
        $sessionId = strtolower(trim((string)($_GET['session_id'] ?? '')));
        if (!preg_match('/^[a-f0-9]{32}$/D', $sessionId)) $this->jsonResponse(['success' => false, 'message' => 'Phiên quét không hợp lệ.'], 400);
        $issued = $_SESSION[self::RECOGNITION_SESSION_KEY] ?? [];
        if (!is_array($issued) || !array_key_exists($sessionId, $issued)) $this->jsonResponse(['success' => false, 'message' => 'Phiên quét đã hết hạn.'], 404);
        try { $payload = $this->ai->recognitionSessionStatus($sessionId); }
        catch (Throwable $exception) { $this->jsonResponse(['success' => false, 'state' => 'OFFLINE', 'message' => 'Dịch vụ nhận diện hiện chưa sẵn sàng.'], 503); }
        if (($payload['success'] ?? false) === true && ($payload['state'] ?? '') === 'COMPLETED') {
            $result = $payload['result'] ?? [];
            if (is_array($result) && ($result['recognized'] ?? false) === true) {
                $employeeId = filter_var($result['ma_nv'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
                $result['ho_ten'] = is_int($employeeId) ? ($this->currentEmployeeName($employeeId) ?? '') : '';
                $payload['result'] = $result;
            }
            $presence = $_SESSION['kiosk_auto_presence'] ?? null;
            $processed = $_SESSION['kiosk_presence_processed_sessions'] ?? [];
            if (is_array($presence) && is_array($result) && !isset($processed[$sessionId])) {
                $processed[$sessionId] = time();
                if (($result['recognized'] ?? false) === true) {
                    $employeeId = filter_var($result['ma_nv'] ?? null, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
                    if (is_int($employeeId) && (int)($presence['employee_id'] ?? 0) === $employeeId) {
                        $payload['presence_blocked'] = true;
                        $presence['unknown_sessions'] = 0;
                        $_SESSION['kiosk_auto_presence'] = $presence;
                    } elseif (is_int($employeeId)) {
                        unset($_SESSION['kiosk_auto_presence']);
                    }
                } elseif (($result['retry_reason'] ?? '') === 'NO_FACE') {
                    unset($_SESSION['kiosk_auto_presence']);
                } elseif (($result['retry_reason'] ?? '') === 'UNKNOWN') {
                    $presence['unknown_sessions'] = (int)($presence['unknown_sessions'] ?? 0) + 1;
                    if ($presence['unknown_sessions'] >= 2) unset($_SESSION['kiosk_auto_presence']);
                    else $_SESSION['kiosk_auto_presence'] = $presence;
                }
                if (count($processed) > 50) $processed = array_slice($processed, -30, null, true);
                $_SESSION['kiosk_presence_processed_sessions'] = $processed;
            }
        }
        $this->jsonResponse($payload, 200);
    }

    /** Record only after resolving the employee from a completed internal AI session. */
    public function recordAttendance(): void
    {
        $this->requireKioskAccess();
        if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
            $this->jsonResponse(['state' => 'RETRY', 'message' => 'Chỉ chấp nhận POST.'], 405);
        }
        if (!CsrfToken::isValid()) {
            $this->jsonResponse(['state' => 'RETRY', 'message' => 'Phiên đã hết hạn. Tải lại màn hình chấm công.'], 400);
        }
        if (!$this->autoPilotEnabled()) {
            $this->jsonResponse([
                'state' => 'PREVIEW_ONLY',
                'code' => 'KIOSK_AUTO_PILOT_DISABLED',
                'message' => 'Chấm công tự động hiện chưa được bật trên ứng dụng này.',
            ], 423);
        }

        $rawSessionId = $_POST['session_id'] ?? null;
        $sessionId = is_string($rawSessionId) ? strtolower(trim($rawSessionId)) : '';
        if (!preg_match('/^[a-f0-9]{32}$/D', $sessionId)) {
            $this->jsonResponse(['state' => 'RETRY', 'message' => 'Phiên nhận diện không hợp lệ. Vui lòng quét lại.'], 400);
        }
        $issued = $_SESSION[self::RECOGNITION_SESSION_KEY] ?? [];
        if (!is_array($issued)) {
            $issued = [];
        }
        $this->pruneIssuedSessions($issued);
        $_SESSION[self::RECOGNITION_SESSION_KEY] = $issued;
        if (!array_key_exists($sessionId, $issued)) {
            $this->jsonResponse(['state' => 'RETRY', 'message' => 'Phiên quét không thuộc màn hình chấm công này. Hãy quét lại.'], 403);
        }
        $rawDeviceId = $_POST['device_id'] ?? null;
        $deviceId = filter_var($rawDeviceId, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
        if (!is_int($deviceId)) {
            $this->jsonResponse(['state' => 'RETRY', 'message' => 'Thiết bị chấm công không hợp lệ.'], 400);
        }
        try {
            $this->assertCloneDatabase();
            if ($this->devices->findById($deviceId) === null) {
                $this->jsonResponse([
                    'state' => 'RETRY',
                    'message' => 'Không tìm thấy thiết bị chấm công.',
                    ...$this->recognizedEmployeeForSession($sessionId),
                ], 404);
            }
            $verified = $this->recognizedEmployeeForSession($sessionId);
            if ($verified === []) {
                $this->jsonResponse(['state' => 'UNKNOWN', 'message' => 'Không nhận diện được khuôn mặt. Hãy thử lại.'], 200);
            }
            $presence = $_SESSION['kiosk_auto_presence'] ?? null;
            if (is_array($presence) && (int)($presence['employee_id'] ?? 0) === (int)$verified['employee_id']) {
                $this->jsonResponse([
                    'state' => 'PRESENCE_HELD',
                    'employee_id' => (int)$verified['employee_id'],
                    'employee_name' => $verified['employee_name'],
                    'message' => 'Đã nhận diện lượt này. Chờ người rời khung hình trước lượt kế tiếp.',
                ], 200);
            }
            $result = $this->attendance->recordFromRecognitionSession($sessionId, $deviceId, $_SESSION, 'AUTO');
            if (isset($result['employee_id'])) {
                $result['employee_name'] = (int)$result['employee_id'] === (int)$verified['employee_id']
                    ? $verified['employee_name']
                    : '';
            }
            if (($result['state'] ?? '') === 'SUCCESS') {
                OperationalLogger::record('KIOSK', 'INFO', 'Chấm công đã được ghi nhận sau khi cơ sở dữ liệu xác nhận.');
                $_SESSION['kiosk_auto_presence'] = [
                    'employee_id' => (int)$result['employee_id'],
                    'recorded_at' => time(),
                    'unknown_sessions' => 0,
                ];
            }
        } catch (Throwable $exception) {
            error_log('Attendance terminal request failed: ' . $exception->getMessage());
            $this->jsonResponse([
                'state' => 'OFFLINE',
                'message' => 'Không kết nối được máy chủ.',
                ...$this->recognizedEmployeeForSession($sessionId),
            ], 503);
        }

        $status = ($result['state'] ?? '') === 'OFFLINE' ? 503
            : (($result['state'] ?? '') === 'PROCESSING' ? 202 : 200);
        $this->jsonResponse($result, $status);
    }

    /** Revoke a pending recognition token when an Admin cancels the confirmation. */
    public function cancelAttendanceConfirmation(): void
    {
        AuthController::requireAdmin();
        if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST') {
            $this->jsonResponse(['success' => false, 'message' => 'Chỉ chấp nhận POST.'], 405);
        }
        if (!CsrfToken::isValid()) {
            $this->jsonResponse(['success' => false, 'message' => 'Phiên đã hết hạn. Tải lại màn hình chấm công.'], 400);
        }

        $rawSessionId = $_POST['session_id'] ?? null;
        $sessionId = is_string($rawSessionId) ? strtolower(trim($rawSessionId)) : '';
        if (!preg_match('/^[a-f0-9]{32}$/D', $sessionId)) {
            $this->jsonResponse(['success' => false, 'message' => 'Phiên quét không hợp lệ.'], 400);
        }

        $issued = $_SESSION[self::RECOGNITION_SESSION_KEY] ?? [];
        if (!is_array($issued) || !array_key_exists($sessionId, $issued)) {
            $this->jsonResponse(['success' => false, 'message' => 'Phiên quét đã hết hạn hoặc đã được hủy.'], 404);
        }
        unset($issued[$sessionId]);
        $_SESSION[self::RECOGNITION_SESSION_KEY] = $issued;
        $this->jsonResponse(['success' => true, 'state' => 'CANCELLED'], 200);
    }

    /** Include a name only when AI1 has already completed and verified this session. */
    private function recognizedEmployeeForSession(string $sessionId): array
    {
        try {
            $session = $this->ai->recognitionSessionStatus($sessionId);
            $result = $session['result'] ?? null;
            if (($session['success'] ?? false) !== true
                || ($session['state'] ?? '') !== 'COMPLETED'
                || !is_array($result)
                || ($result['recognized'] ?? false) !== true) {
                return [];
            }

            $employeeId = filter_var(
                $result['ma_nv'] ?? null,
                FILTER_VALIDATE_INT,
                ['options' => ['min_range' => 1]]
            );
            if (!is_int($employeeId)) {
                return [];
            }

            $name = $this->currentEmployeeName($employeeId);
            return $name === null ? [] : [
                'employee_id' => $employeeId,
                'employee_name' => $name,
            ];
        } catch (Throwable) {
            return [];
        }
    }

    /** AI returns an ID; the current display name comes from the employee record. */
    private function currentEmployeeName(int $employeeId): ?string
    {
        try {
            $employee = $this->employees->findById($employeeId);
            return $employee === null ? null : (string)$employee['HoTen'];
        } catch (Throwable $exception) {
            error_log('Kiosk could not look up the current employee name.');
            return null;
        }
    }

    private function pruneIssuedSessions(array &$issued): void
    {
        $cutoff = time() - 1800;
        foreach ($issued as $sessionId => $createdAt) {
            if (!is_string($sessionId) || !preg_match('/^[a-f0-9]{32}$/D', $sessionId)
                || !is_numeric($createdAt) || (int)$createdAt < $cutoff) {
                unset($issued[$sessionId]);
            }
        }
        while (count($issued) > 50) {
            $oldest = array_key_first($issued);
            if ($oldest === null) {
                break;
            }
            unset($issued[$oldest]);
        }
    }

    private function jsonResponse(array $payload, int $status = 200): void
    {
        http_response_code($status);
        header('Content-Type: application/json; charset=utf-8');
        header('Cache-Control: private, no-store');
        header('X-Content-Type-Options: nosniff');
        echo json_encode($payload, JSON_UNESCAPED_UNICODE | JSON_INVALID_UTF8_SUBSTITUTE);
        exit;
    }

    private function autoPilotEnabled(): bool
    {
        return KioskModelPolicy::allowsAutomaticAttendance();
    }

    private function requireKioskAccess(): void
    {
        if (getenv('KIOSK_AUTO_PILOT_ENABLED') === '1' && LocalRequestGuard::isDirectLoopback()) {
            return;
        }
        AuthController::requireAdmin();
    }

    /** Fail closed unless the active database connection is the isolated clone. */
    private function assertCloneDatabase(): void
    {
        Database::assertFineTunedCloneConnection();
    }
}

