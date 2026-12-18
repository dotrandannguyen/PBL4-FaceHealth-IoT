<?php
declare(strict_types=1);

// PHP's built-in server invokes this file for every request. Pass existing
// public assets back to the server instead of routing them through the login
// controller (which otherwise returns HTML with status 200 for CSS/JS URLs).
if (PHP_SAPI === 'cli-server') {
    $requestedPath = rawurldecode((string)(parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH) ?: '/'));
    $publicRoot = realpath(__DIR__ . '/public');
    $candidate = realpath(__DIR__ . DIRECTORY_SEPARATOR . ltrim(str_replace(['/', '\\'], DIRECTORY_SEPARATOR, $requestedPath), DIRECTORY_SEPARATOR));
    if ($publicRoot !== false && $candidate !== false && is_file($candidate)) {
        $rootPrefix = rtrim(strtolower($publicRoot), DIRECTORY_SEPARATOR) . DIRECTORY_SEPARATOR;
        if (str_starts_with(strtolower($candidate), $rootPrefix)) {
            return false;
        }
    }
    if (str_starts_with(strtolower($requestedPath), '/public/')) {
        http_response_code(404);
        header('Content-Type: text/plain; charset=utf-8');
        exit('Static asset not found.');
    }
}

require_once __DIR__ . '/Service/Environment.php';
ProjectEnvironment::loadFile(__DIR__ . '/.env');
date_default_timezone_set('Asia/Ho_Chi_Minh');

require_once __DIR__ . '/Controller/DeviceApiController.php';

$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';
$requestPath = parse_url($_SERVER['REQUEST_URI'] ?? '/', PHP_URL_PATH) ?: '/';
// Local demo UI events are only markers in the native Apache access log.
// No payload, identity, input value, credentials or attendance changes.
if (in_array($requestPath, ['/api/ui-event/tab', '/api/ui-event/button'], true)) {
    $local = in_array($_SERVER['REMOTE_ADDR'] ?? '', ['127.0.0.1', '::1'], true);
    $origin = $_SERVER['HTTP_ORIGIN'] ?? '';
    $validOrigin = in_array($origin, ['http://127.0.0.1:8081', 'http://localhost:8081',
        'http://127.0.0.1:18081', 'http://localhost:18081'], true);
    http_response_code($method === 'POST' && $local && $validOrigin ? 204 : 404);
    exit;
}
$scriptDirectory = str_replace('\\', '/', dirname($_SERVER['SCRIPT_NAME'] ?? '/index.php'));
$applicationBasePath = $scriptDirectory === '/' ? '' : rtrim($scriptDirectory, '/');
$appDbWritesEnabled = getenv('APP_DB_WRITES_ENABLED') === '1';
$deviceTestApisEnabled = getenv('APP_ENV') === 'test' && getenv('DEVICE_TEST_API_ENABLED') === '1';
$deviceTestApiPaths = [
    '/api/device/camera-test',
    '/api/device/camera-test/latest',
    '/api/device/camera-test/latest-db',
    '/api/device/camera-test/image',
    '/api/device/face-test',
    '/api/device/health-test',
    '/api/device/integration-test',
];
$deviceTestApiPaths = array_map(static fn(string $path): string => $applicationBasePath . $path, $deviceTestApiPaths);
if (!$deviceTestApisEnabled && in_array($requestPath, $deviceTestApiPaths, true)) {
    header('Content-Type: application/json; charset=utf-8');
    http_response_code(404);
    echo json_encode([
        'success' => false,
        'code' => 'DEVICE_TEST_ENDPOINT_DISABLED',
        'message' => 'API kiểm thử thiết bị không được bật trong chế độ vận hành.',
    ], JSON_UNESCAPED_UNICODE);
    exit;
}
// This legacy API accepts MaNV from a caller and is never a valid attendance
// authority. Only the server-issued, completed AI recognition-session route may write.
if ($method === 'POST' && $requestPath === '/api/chamcong') {
    header('Content-Type: application/json; charset=utf-8');
    http_response_code(410);
    echo json_encode([
        'success' => false,
        'code' => 'RECOGNITION_SESSION_REQUIRED',
        'message' => 'API chấm công bằng mã nhân viên trực tiếp đã ngừng. Hãy dùng phiên nhận diện khuôn mặt hợp lệ.',
    ], JSON_UNESCAPED_UNICODE);
    exit;
}
$cloneWriteApiPaths = [
    '/api/device/camera-test',
    '/api/device/face-test',
    '/api/device/health-test',
    '/api/device/sensor',
    '/api/iot/start',
    '/api/iot/biometrics',
    '/api/iot/abort',
];
if (!$appDbWritesEnabled && $method === 'POST' && in_array($requestPath, $cloneWriteApiPaths, true)) {
    header('Content-Type: application/json; charset=utf-8');
    http_response_code(423);
    echo json_encode([
        'success' => false,
        'code' => 'APP_DB_WRITES_DISABLED',
        'message' => 'Ứng dụng đang ở chế độ chỉ đọc.',
    ], JSON_UNESCAPED_UNICODE);
    exit;
}

// Public device connectivity probe. It must not initialize a browser session.
if ($requestPath === $applicationBasePath . '/api/device/ping') {
    if ($method !== 'GET') {
        header('Allow: GET');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    (new DeviceApiController())->ping();
}

if ($requestPath === $applicationBasePath . '/api/device/camera-test') {
    if ($method !== 'POST') {
        header('Allow: POST');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    (new DeviceApiController())->cameraTestUpload();
}

if ($requestPath === $applicationBasePath . '/api/device/camera-test/latest') {
    if ($method !== 'GET') {
        header('Allow: GET');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    (new DeviceApiController())->latestCameraTestImage();
}

if ($requestPath === $applicationBasePath . '/api/device/camera-test/latest-db') {
    if ($method !== 'GET') {
        header('Allow: GET');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    (new DeviceApiController())->latestCameraTestImageFromDatabase();
}

if ($requestPath === $applicationBasePath . '/api/device/camera-test/image') {
    if ($method !== 'GET') {
        header('Allow: GET');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    (new DeviceApiController())->cameraTestImageById();
}

if ($requestPath === $applicationBasePath . '/api/device/integration-test') {
    if ($method !== 'GET') {
        header('Allow: GET');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    (new DeviceApiController())->integrationTestIndex();
}

if ($requestPath === $applicationBasePath . '/api/device/face-test') {
    if ($method !== 'POST') {
        header('Allow: POST');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    (new DeviceApiController())->faceTest();
}

if ($requestPath === $applicationBasePath . '/api/device/sensor') {
    if ($method !== 'POST') {
        header('Allow: POST');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    (new DeviceApiController())->receiveHealthReading();
}

if ($requestPath === $applicationBasePath . '/api/iot/start') {
    if ($method !== 'POST') { header('Allow: POST'); http_response_code(405); exit('Method Not Allowed'); }
    (new DeviceApiController())->iotStart();
}
if ($requestPath === $applicationBasePath . '/api/iot/biometrics') {
    if ($method !== 'POST') { header('Allow: POST'); http_response_code(405); exit('Method Not Allowed'); }
    (new DeviceApiController())->iotBiometrics();
}
if ($requestPath === $applicationBasePath . '/api/iot/abort') {
    if ($method !== 'POST') { header('Allow: POST'); http_response_code(405); exit('Method Not Allowed'); }
    (new DeviceApiController())->iotAbort();
}

if ($requestPath === $applicationBasePath . '/api/device/health-test') {
    if ($method !== 'POST') {
        header('Allow: POST');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    (new DeviceApiController())->healthTest();
}

require_once __DIR__ . '/Security/CsrfToken.php';

if (session_status() !== PHP_SESSION_ACTIVE) {
    ini_set('session.use_strict_mode', '1');
    ini_set('session.use_only_cookies', '1');
    $isHttps = isset($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== '' && $_SERVER['HTTPS'] !== 'off';
    session_set_cookie_params([
        'lifetime' => 0,
        'path' => '/',
        'secure' => $isHttps,
        'httponly' => true,
        'samesite' => 'Lax',
    ]);
    session_start();
}

CsrfToken::token();

require_once __DIR__ . '/Controller/AuthController.php';
require_once __DIR__ . '/Controller/EmployeeController.php';
require_once __DIR__ . '/Controller/DashboardController.php';
require_once __DIR__ . '/Controller/ShiftController.php';
require_once __DIR__ . '/Controller/AttendanceController.php';
require_once __DIR__ . '/Controller/MonthlyAttendanceController.php';
require_once __DIR__ . '/Controller/AiController.php';
require_once __DIR__ . '/Controller/MonitoringController.php';
require_once __DIR__ . '/Controller/MyController.php';
require_once __DIR__ . '/Controller/FaceEnrollmentController.php';
require_once __DIR__ . '/Controller/DeviceController.php';
require_once __DIR__ . '/Controller/KioskController.php';

$authController = new AuthController();
$controller = new EmployeeController();
$dashboardController = new DashboardController();
$shiftController = new ShiftController();
$attendanceController = new AttendanceController();
$aiController = new AiController();
$monitoringController = new MonitoringController();
$myController = new MyController();
$faceEnrollmentController = new FaceEnrollmentController();
$deviceController = new DeviceController();
$kioskController = new KioskController();
$action = $_GET['action'] ?? 'index';
$cloneWriteActions = [
    'store', 'update', 'delete_employee', 'soft_delete_employee', 'restore_employee',
    'assign_shift', 'bulk_assign_shift', 'unassign_shift',
    'create_shift', 'update_shift', 'delete_shift', 'disable_shift', 'enable_shift',
    'face_enrollment_complete', 'face_registration_delete',
];
// The legacy bulk_assign_shift URL is also used as a page link. GET only
// renders the existing shift screen with the batch form expanded; it never writes.
if ($action === 'bulk_assign_shift' && $method === 'GET') {
    $shiftController->index();
    return;
}

// Browser form submissions need an HTML/PRG response so the user sees the
// locked-write message and retains their selections. API write guards remain JSON.
if (!$appDbWritesEnabled && $action === 'bulk_assign_shift' && $method === 'POST') {
    $shiftController->rejectBulkAssignWhenWritesDisabled();
    return;
}

if (!$appDbWritesEnabled && $method === 'POST' && in_array($action, $cloneWriteActions, true)) {
    header('Content-Type: application/json; charset=utf-8');
    http_response_code(423);
    echo json_encode([
        'success' => false,
        'code' => 'APP_DB_WRITES_DISABLED',
        'message' => 'Ứng dụng đang ở chế độ chỉ đọc.',
    ], JSON_UNESCAPED_UNICODE);
    exit;
}

if ($action === 'man-hinh-cham-cong' && $method === 'GET') {
    $kioskController->index();
    return;
}

if ($action === 'kiosk_record_attendance' && $method === 'POST') {
    $kioskController->recordAttendance();
    return;
}

if ($action === 'kiosk_attendance_cancel' && $method === 'POST') {
    $kioskController->cancelAttendanceConfirmation();
    return;
}

if ($action === 'kiosk_recognition_start' && $method === 'POST') {
    $kioskController->startRecognition();
    return;
}

if ($action === 'kiosk_recognition_status' && $method === 'GET') {
    $kioskController->recognitionStatus();
    return;
}

if ($action === 'kiosk_touch_status' && $method === 'GET') {
    $kioskController->touchStatus();
    return;
}

if ($action === 'kiosk_camera_frame' && $method === 'GET') {
    $kioskController->cameraFrame();
    return;
}

if ($action === 'kiosk_enrollment_status' && $method === 'GET') {
    $faceEnrollmentController->deviceStatus();
    return;
}

if ($requestPath === '/api/chamcong') {
    if ($method !== 'POST') {
        header('Allow: POST');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    $attendanceController->recordApi();
    return;
}

if ($action === 'internal_face_gallery' && $method === 'GET') {
    $aiController->internalFaceGallery();
    return;
}

if ($action === 'face_recognition_start' && $method === 'POST') {
    $aiController->startRecognitionSession();
    return;
}

if ($action === 'face_recognition_status' && $method === 'GET') {
    $aiController->recognitionSessionStatus();
    return;
}

if ($action === 'face_image' && $method === 'GET') {
    $faceEnrollmentController->image();
    return;
}

if ($action === 'face_camera_frame' && $method === 'GET') {
    $faceEnrollmentController->frame();
    return;
}

if ($action === 'face_enrollment_preview' && $method === 'GET') {
    $faceEnrollmentController->sessionPreview();
    return;
}

if ($action === 'face_enrollment_start' && $method === 'POST') {
    $faceEnrollmentController->start();
    return;
}

if ($action === 'face_enrollment_pose' && $method === 'POST') {
    $faceEnrollmentController->inspectPose();
    return;
}

if ($action === 'face_enrollment_capture' && $method === 'POST') {
    $faceEnrollmentController->capture();
    return;
}

if ($action === 'face_enrollment_complete' && $method === 'POST') {
    $faceEnrollmentController->complete();
    return;
}

if ($action === 'face_enrollment_cancel' && $method === 'POST') {
    $faceEnrollmentController->cancel();
    return;
}

if ($action === 'face_registration_delete' && $method === 'POST') {
    $faceEnrollmentController->deleteRegistration();
    return;
}

$faceEnrollmentActions = [
    'face_enrollment_start' => 'start',
    'face_enrollment_pose' => 'inspectPose',
    'face_enrollment_capture' => 'capture',
    'face_enrollment_complete' => 'complete',
    'face_enrollment_cancel' => 'cancel',
    'face_registration_delete' => 'deleteRegistration',
];
if (isset($faceEnrollmentActions[$action]) && $method === 'POST') {
    $faceEnrollmentController->{$faceEnrollmentActions[$action]}();
    return;
}

if ($action === 'login' && $method === 'GET') {
    $authController->showLogin();
    return;
}

if ($action === 'login' && $method === 'POST') {
    $authController->login();
    return;
}

if ($action === 'logout' && $method === 'POST') {
    $authController->logout();
    return;
}

if ($action === 'index' && $method === 'GET') {
    $controller->index();
    return;
}

if ($action === 'dashboard' && $method === 'GET') {
    $dashboardController->index();
    return;
}

if ($action === 'create' && $method === 'GET') {
    $controller->createForm();
    return;
}

if ($action === 'store' && $method === 'POST') {
    $controller->store();
    return;
}

if ($action === 'edit' && $method === 'GET') {
    $controller->editForm($controller->requestedEmployeeId());
    return;
}

if ($action === 'update' && $method === 'POST') {
    $controller->update($controller->requestedEmployeeId());
    return;
}

if ($action === 'delete_employee' && $method === 'POST') {
    $controller->delete();
    return;
}

if ($action === 'soft_delete_employee' && $method === 'POST') {
    $controller->softDelete();
    return;
}

if ($action === 'restore_employee' && $method === 'POST') {
    $controller->restore();
    return;
}

if ($action === 'shifts' && $method === 'GET') {
    $shiftController->index();
    return;
}

if ($action === 'assign_shift' && $method === 'POST') {
    $shiftController->assign();
    return;
}

if ($action === 'bulk_assign_shift' && $method === 'POST') {
    $shiftController->bulkAssign();
    return;
}


if ($action === 'unassign_shift' && $method === 'POST') {
    $shiftController->unassign();
    return;
}

if ($action === 'create_shift' && $method === 'POST') {
    $shiftController->createShift();
    return;
}

if ($action === 'update_shift' && $method === 'POST') {
    $shiftController->updateShift();
    return;
}

if ($action === 'delete_shift' && $method === 'POST') {
    $shiftController->deleteShift();
    return;
}

if ($action === 'disable_shift' && $method === 'POST') {
    $shiftController->disableShift();
    return;
}

if ($action === 'enable_shift' && $method === 'POST') {
    $shiftController->enableShift();
    return;
}

if ($action === 'leave') {
    if (!in_array($method, ['GET', 'POST'], true)) {
        header('Allow: GET, POST');
        http_response_code(405);
        exit('Method Not Allowed');
    }
    require_once __DIR__ . '/Controller/LeaveController.php';
    (new LeaveController())->handle($method, $appDbWritesEnabled);
    return;
}

if ($action === 'monthly_attendance' && $method === 'GET') {
    (new MonthlyAttendanceController())->index();
    return;
}

if ($action === 'attendance_manual' && $method === 'POST') {
    require_once __DIR__ . '/Controller/ManualAttendanceController.php';
    (new ManualAttendanceController())->store();
    return;
}

if ($action === 'attendance' && $method === 'GET') {
    $attendanceController->index();
    return;
}

if ($action === 'live_attendance_feed' && $method === 'GET') {
    $attendanceController->liveAttendanceFeed();
    return;
}

if ($action === 'devices' && $method === 'GET') {
    $deviceController->index();
    return;
}

if ($action === 'scan_history_image' && $method === 'GET') {
    $attendanceController->sendScanHistoryImage();
    return;
}

if ($action === 'monitoring' && $method === 'GET') {
    $monitoringController->index();
    return;
}

if ($action === 'health' && $method === 'GET') {
    $query = $_GET;
    $query['action'] = 'monitoring';
    if (isset($query['page'])) {
        $query['health_page'] = $query['page'];
    }
    unset($query['page']);
    header('Location: /?' . http_build_query($query), true, 302);
    return;
}

if ($action === 'my' && $method === 'GET') {
    $myController->index();
    return;
}

if (in_array($action, ['my_attendance_image_in', 'my_attendance_image_out'], true) && $method === 'GET') {
    $myController->sendEvidence($action === 'my_attendance_image_in' ? 'in' : 'out');
    return;
}

if ($action === 'attendance_image_in' && $method === 'GET') {
    $attendanceController->sendEvidence('in');
    return;
}

if ($action === 'attendance_image_out' && $method === 'GET') {
    $attendanceController->sendEvidence('out');
    return;
}

if (in_array($action, ['index', 'dashboard', 'create', 'store', 'edit', 'update', 'delete_employee', 'soft_delete_employee', 'restore_employee', 'login', 'logout', 'shifts', 'assign_shift', 'bulk_assign_shift', 'unassign_shift', 'create_shift', 'update_shift', 'delete_shift', 'disable_shift', 'enable_shift', 'attendance', 'attendance_manual', 'monthly_attendance', 'live_attendance_feed', 'devices', 'scan_history_image', 'health', 'monitoring', 'attendance_image_in', 'attendance_image_out', 'my', 'my_attendance_image_in', 'my_attendance_image_out', 'internal_face_gallery', 'face_image', 'face_camera_frame', 'face_enrollment_preview', 'face_recognition_start', 'face_recognition_status', 'man-hinh-cham-cong', 'kiosk_record_attendance', 'kiosk_attendance_cancel', 'kiosk_recognition_start', 'kiosk_recognition_status', 'kiosk_touch_status', 'kiosk_camera_frame', 'kiosk_enrollment_status', ...array_keys($faceEnrollmentActions)], true)) {
    $allowedMethods = match ($action) {
        'login' => 'GET, POST',
        'store', 'update', 'delete_employee', 'logout', 'soft_delete_employee', 'restore_employee', 'assign_shift', 'bulk_assign_shift', 'unassign_shift', 'create_shift', 'update_shift', 'delete_shift', 'disable_shift', 'enable_shift', 'kiosk_record_attendance', 'kiosk_attendance_cancel', 'kiosk_recognition_start', 'attendance_manual' => 'POST',
        'internal_face_gallery', 'face_image', 'face_camera_frame', 'face_enrollment_preview', 'face_recognition_status', 'kiosk_recognition_status', 'kiosk_touch_status', 'kiosk_camera_frame', 'attendance_image_in', 'attendance_image_out', 'scan_history_image', 'my', 'my_attendance_image_in', 'my_attendance_image_out', 'health', 'monitoring', 'monthly_attendance', 'live_attendance_feed', 'devices', 'man-hinh-cham-cong', 'kiosk_enrollment_status' => 'GET',
        'face_recognition_start' => 'POST',
        default => isset($faceEnrollmentActions[$action]) ? 'POST' : 'GET',
    };
    header('Allow: ' . $allowedMethods);
    http_response_code(405);
    exit('Method Not Allowed');
}

http_response_code(404);
echo 'Không tìm thấy trang được yêu cầu.';
