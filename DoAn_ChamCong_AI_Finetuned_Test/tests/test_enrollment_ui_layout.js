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
    assert.match(css, /\.terminal-enrollment-banner\[hidden\]\s*\{\s*display:\s*none/);
    assert.match(js, /Đã chụp đủ 5 góc · Chờ quản lý xác nhận/);
    assert.doesNotMatch(js, /diagnosticsFor\(payload\)/);
});

test('admin confirmation keeps captured thumbnails without a second camera preview', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /const showCompletedReview = \(duplicateCheck, demoBypassEnabled = false\) =>/);
    assert.doesNotMatch(js, /getUserMedia|face_camera_frame/);
    assert.match(js, /captureButton\.hidden = true/);
    assert.match(js, /showCapturedThumbnails\(captured, captured, true\)/);
    assert.match(js, /completeButton\.disabled = !canSaveCurrentBatch\(\)/);
    assert.match(js, /Chưa thể tự kiểm tra khuôn mặt trùng/);
    assert.doesNotMatch(js, /Kết quả vẫn là CHECK_UNAVAILABLE, không phải CLEAR/);
});

test('local demo save requires the exact uncalibrated reason and an explicit confirmation', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /check\?\.reason === 'THRESHOLD_NOT_CALIBRATED'/);
    assert.match(js, /window\.confirm\(/);
    assert.match(js, /if \(confirmDemoUnverified\) values\.confirm_demo_unverified = '1'/);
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
    assert.match(view, /Xem hình và làm theo hướng dẫn trên màn hình chấm công/);
    assert.match(view, /data-face-begin/);
    assert.ok(js.includes('if (!root.open) root.showModal()'));
    assert.ok(js.includes("const { response, payload } = await post('face_enrollment_start'"));
    assert.match(js, /beginButton\.addEventListener\('click'/);
    assert.match(js, /window\.open\('about:blank'/);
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

test('review keeps only cancel and save actions visible despite button display styles', () => {
    const js = read('public/js/face_enrollment.js');
    const css = read('public/css/app.css');
    const review = js.match(/const showCompletedReview = [\s\S]*?\n    };/)?.[0] || '';
    assert.match(review, /setSetupLocked\(true\)/);
    for (const action of ['captureButton', 'manualFallbackButton', 'terminalLink']) {
        assert.match(review, new RegExp(action + '\\.hidden = true'));
    }
    for (const action of ['cancelButton', 'completeButton']) {
        assert.match(review, new RegExp(action + '\\.hidden = false'));
    }
    assert.match(css, /\.face-enrollment-actions > \[hidden\]\s*\{\s*display: none !important;/);
    assert.match(css, /\.face-enrollment-feedback:empty\s*\{\s*display: none;/);
});
