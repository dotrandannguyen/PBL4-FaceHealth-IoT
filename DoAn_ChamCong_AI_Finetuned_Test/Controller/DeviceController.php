<?php
declare(strict_types=1);

require_once __DIR__ . '/../Model/BO/DeviceBO.php';
require_once __DIR__ . '/../Service/AttendanceCameraBinding.php';
require_once __DIR__ . '/AuthController.php';

final class DeviceController
{
    /** Hiển thị danh sách thiết bị đã khai báo, không điều khiển thiết bị. */
    public function index(): void
    {
        AuthController::requireAdmin();

        $devices = [];
        $error = null;
        $attendanceCameraDeviceId = null;
        try {
            $devices = (new DeviceBO())->findAll();
            $attendanceCameraDeviceId = AttendanceCameraBinding::deviceId($devices);
        } catch (Throwable $exception) {
            error_log('Device list read failed: ' . $exception->getMessage());
            http_response_code(500);
            $error = 'Không thể tải danh sách thiết bị. Vui lòng thử lại sau.';
        }

        $pageTitle = 'Thiết bị';
        require __DIR__ . '/../View/devices/index.php';
    }
}


