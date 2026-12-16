'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const read = (relative) => fs.readFileSync(path.join(__dirname, '..', relative), 'utf8');

test('enrollment exposes a start control and the Kiosk link', () => {
    const view = read('View/employees/form.php');
    const js = read('public/js/face_enrollment.js');
    assert.match(view, /data-face-begin/);
    assert.match(view, /data-face-terminal-link/);
    assert.match(js, /beginButton\.addEventListener\('click'/);
    assert.match(js, /credentials: 'same-origin'/);
});

test('AUTO and MANUAL Enrollment both use the shared Kiosk camera', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /action=man-hinh-cham-cong&device_id/);
    assert.match(js, /await beginEnrollment\(selectedMode, terminalWindow\)/);
    assert.doesNotMatch(js, /new VideoCapture|VideoCapture\(/);
});

test('camera failure surface gives a clear user message and preserves retry support', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /Không thể bắt đầu đăng ký\. Vui lòng thử lại/);
    assert.match(js, /setSetupLocked\(false\);[\s\S]*?feedback\.textContent = message/);
    assert.match(js, /payload\.message/);
    assert.match(read('View/employees/form.php'), /Mở màn hình chấm công/);
});
test('AUTO polling has a defined idempotent stop/start lifecycle', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /const stopPosePolling = \(\) => \{/);
    assert.match(js, /window\.clearInterval\(poseTimer\)/);
    assert.match(js, /poseTimer = null/);
    assert.match(js, /const startPosePolling = \(mode\) => \{/);
    assert.match(js, /startPosePolling\(mode\)/);
});

test('completed five-sample AUTO session survives reload and can restore review thumbnails', () => {
    const js = read('public/js/face_enrollment.js');
    const controller = read('Controller/FaceEnrollmentController.php');
    assert.match(js, /const restorePendingEnrollment = async \(\) =>/);
    assert.match(js, /showCapturedThumbnails\(0, captured, true\)/);
    assert.match(js, /payload\.state === 'AWAITING_CONFIRMATION'/);
    assert.match(js, /if \(captured >= poses\.length\) return/);
    assert.match(controller, /count\(\$state\['samples'\] \?\? \[\]\) === count\(self::POSES\)/);
    assert.match(controller, /discard_completed/);
});

test('Save action posts CSRF-protected request once and displays server message on failure', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /const body = new URLSearchParams\(\{ _csrf_token: csrfToken, \.\.\.values \}\)/);
    assert.match(js, /post\('face_enrollment_complete'/);
    assert.match(js, /if \(completeBusy \|\| completeButton\.disabled \|\| completeButton\.hidden\) return/);
    assert.match(js, /friendlyMessage\(payload\.message, 'Không thể lưu 5 ảnh khuôn mặt/);
});
