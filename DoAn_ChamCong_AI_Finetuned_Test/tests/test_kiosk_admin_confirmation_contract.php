<?php
declare(strict_types=1);
$root = dirname(__DIR__);
$controller = file_get_contents($root . '/Controller/KioskController.php');
$view = file_get_contents($root . '/View/attendance/kiosk.php');
$frontend = file_get_contents($root . '/public/js/man_hinh_cham_cong.js');
$router = file_get_contents($root . '/index.php');
$env = file_get_contents($root . '/.env');
$launcher = file_get_contents($root . '/scripts/start_test_clone.ps1');
$database = file_get_contents($root . '/Model/Database/Database.php');
$checks = [
    'AUTO PILOT is durable and enabled for the clone' => str_contains($env, "KIOSK_AUTO_PILOT_ENABLED=1") && str_contains($launcher, "KIOSK_AUTO_PILOT_ENABLED -ne '1'"),
    'Kiosk guests are limited to loopback in AUTO PILOT' => str_contains($controller, "in_array(\$remote, ['127.0.0.1', '::1'], true)"),
    'Kiosk calls database-layer clone guard before write' => str_contains($controller, 'Database::assertFineTunedCloneConnection()') && str_contains($database, "doan_chamcong_ai_finetuned_test") && str_contains($database, "pbl4_finetuned_app@"),
    'Kiosk POST keeps CSRF validation' => str_contains($controller, 'CsrfToken::isValid()'),
    'Attendance identity is read from internal recognition result' => str_contains($controller, 'recordFromRecognitionSession($sessionId, $deviceId, $_SESSION, \'AUTO\')'),
    'No frontend-supplied employee identity reaches kiosk write' => preg_match('/const recordAttendance = async \\(sessionId\\) => \\{([\\s\\S]*?)return \\{ response, payload: await readJson\\(response\\) \\};/m', $frontend, $recordBlock) === 1 && !str_contains($recordBlock[1], 'employee_id'),
    'No Admin confirmation gate or form remains' => !str_contains($controller, 'ADMIN_CONFIRMATION_REQUIRED') && !str_contains($view, 'data-terminal-confirmation') && !str_contains($frontend, 'confirm_attendance'),
    'AUTO loop uses kiosk-scoped status and camera routes' => str_contains($frontend, 'kiosk_recognition_status') && str_contains($frontend, 'kiosk_camera_frame') && str_contains($router, "'kiosk_recognition_status'"),
    'Generic employee-ID attendance API remains retired' => str_contains($router, "RECOGNITION_SESSION_REQUIRED") && str_contains($router, 'http_response_code(410)') && !str_contains($env, 'KIOSK_ATTENDANCE_WRITES_ENABLED'),
    'Automatic scanning waits for camera and result overlay' => str_contains($frontend, 'scheduleAutoScan(500)') && str_contains($frontend, 'scheduleAutoScan(900)') && str_contains($frontend, 'if (!deviceReady || scanLocked || enrollmentScanLock || document.hidden) return;'),
    'AI attendance_ready guard was not weakened in AI service' => !str_contains(file_get_contents($root . '/AI/Service/ai_service.py'), "attendance_ready = True"),
];
$failed = 0;
foreach ($checks as $name => $passed) {
    echo ($passed ? 'PASS' : 'FAIL') . " - {$name}\n";
    if (!$passed) $failed++;
}
exit($failed === 0 ? 0 : 1);
