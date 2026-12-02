'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const read = (relative) => fs.readFileSync(path.join(__dirname, '..', relative), 'utf8');

test('kiosk enrollment uses one compact banner above the camera, without debug/list overlay', () => {
    const view = read('View/attendance/kiosk.php');
    const css = read('public/css/man_hinh_cham_cong.css');
    const js = read('public/js/man_hinh_cham_cong.js');
    const banner = view.indexOf('data-terminal-enrollment');
    const camera = view.indexOf('data-terminal-camera-wrap');
    assert.ok(banner >= 0 && camera > banner, 'The instruction banner must precede the camera element.');
    assert.match(view, /data-terminal-enrollment-message/);
    assert.match(view, /data-terminal-enrollment-progress/);
    assert.doesNotMatch(view, /data-terminal-enrollment-(?:diagnostics|steps|pose|employee)/);
    assert.match(css, /\.terminal-enrollment-banner[\s\S]*?min-height:\s*56px/);
    assert.match(js, /Đã đủ 5 góc · Chờ quản lý xác nhận lưu\./);
    assert.doesNotMatch(js, /diagnosticsFor\(payload\)/);
});

test('admin confirmation state hides the empty camera but keeps captured thumbnails', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /const showCompletedReview = \(duplicateCheck, demoBypassEnabled = false\) =>/);
    assert.match(js, /cameraWrap\.hidden = true/);
    assert.match(js, /cameraEmpty\.hidden = true/);
    assert.match(js, /showCapturedThumbnails\(captured, captured, true\)/);
    assert.match(js, /completeButton\.disabled = !canSaveCurrentBatch\(\)/);
    assert.match(js, /Chế độ thử nghiệm: chưa thể kiểm tra khuôn mặt trùng/);
    assert.doesNotMatch(js, /Kết quả vẫn là CHECK_UNAVAILABLE, không phải CLEAR/);
});

test('local demo save requires the exact uncalibrated reason and an explicit confirmation', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /check\?\.reason === 'THRESHOLD_NOT_CALIBRATED'/);
    assert.match(js, /window\.confirm\(/);
    assert.match(js, /confirm_demo_unverified: '1'/);
    assert.doesNotMatch(js, /CALIBRATION_REPORT_MISSING'[\s\S]{0,100}demoReasonAllowed/);
});


test('employee enrollment is isolated in an on-demand dialog and never opens the camera on page load', () => {
    const view = read('View/employees/form.php');
    const js = read('public/js/face_enrollment.js');
    assert.match(view, /<dialog class="face-enrollment-dialog"[^>]*data-face-enrollment/);
    assert.match(view, /data-face-dialog-close/);
    assert.match(view, /data-face-device/);
    assert.match(view, /data-face-mode/);
    assert.doesNotMatch(view, /<div class="face-enrollment"[^>]*data-face-enrollment/);
    assert.match(view, /Camera chỉ hoạt động trong phiên đăng ký này/);
    assert.ok(js.includes('if (!root.open) root.showModal()'));
    assert.ok(js.includes("const { response, payload } = await post('face_enrollment_start'"));
    assert.ok(js.includes('setCamera(true);'));
    assert.match(js, /stopPosePolling/);
    assert.ok(js.includes("root.addEventListener('cancel'"));
});

test('employee face status distinguishes saved embeddings from the current registration session', () => {
    const view = read('View/employees/form.php');
    assert.match(view, /status-pill--success/);
    assert.match(view, /status-pill--neutral/);
    assert.match(view, /\$faceRegistered = \$faceCount >= 5/);
    assert.doesNotMatch(view, /embedding Fine-tuned|Mã mẫu|\$faceCount embedding/);
    assert.match(view, /Đăng ký khuôn mặt/);
    assert.match(view, /Cập nhật khuôn mặt/);
});
