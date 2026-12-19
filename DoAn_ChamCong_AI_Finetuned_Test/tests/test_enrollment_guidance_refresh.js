'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const read = (relative) => fs.readFileSync(path.join(__dirname, '..', relative), 'utf8');

test('employee enrollment supplies a guarded state node for the Admin flow', () => {
    const view = read('View/employees/form.php');
    const js = read('public/js/face_enrollment.js');
    assert.match(view, /class="face-enrollment-progress"[^>]*data-face-guide[^>]*data-state="adjust"/);
    assert.match(js, /const setGuideState = \(state\) => \{\s*if \(guide\) guide\.dataset\.state = state;/);
    assert.equal((js.match(/guide\.dataset\.state/g) || []).length, 1,
        'All UI state writes must pass through the null-safe helper.');
});

test('Kiosk enrollment instructions refresh promptly and use the shared pose helper', () => {
    const js = read('public/js/man_hinh_cham_cong.js');
    assert.match(js, /const ENROLLMENT_STATUS_POLL_MS = 250;/);
    assert.match(js, /setTimeout\(refreshEnrollmentStatus, ENROLLMENT_STATUS_POLL_MS\)/);
    assert.match(js, /AI1PoseGuidance\.kioskInstruction\(/);
    assert.match(js, /enrollmentMessage\.textContent = state === 'AWAITING_CONFIRMATION'/);
});

test('Kiosk enrollment instruction typography is reduced modestly on desktop and mobile', () => {
    const css = read('public/css/man_hinh_cham_cong.css');
    assert.match(css, /\.terminal-enrollment-instruction[^\n]*clamp\(19px, 2vw, 30px\)/);
    assert.match(css, /\.terminal-enrollment-instruction[^\n]*clamp\(18px, 4\.6vw, 23px\)/);
});
test('server-accepted enrollment is preserved if the Admin UI needs recovery', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /if \(enrollmentSessionOpen\) \{[\s\S]*?startPosePolling\(selectedMode\)/);
    assert.match(js, /terminalWindow\.location = terminalLink\.href/);
});

test('capture transition immediately guides the next pose instead of using stale angles', () => {
    const vm = require('node:vm');
    const sandbox = { window: {} };
    vm.runInNewContext(read('public/js/face_pose_guidance.js'), sandbox);
    const { instruction } = sandbox.window.AI1PoseGuidance;
    const previousRightFrame = {
        yaw: -26, pitch: 0, quality_ok: false, quality_instruction: 'Old frame',
        pose_ok: true, observation_status: 'CAPTURED',
    };
    assert.match(instruction(previousRightFrame, 'up'), /^Ngẩng/);
    assert.match(instruction({ feedback_code: 'CAPTURED', pose_ok: true }, 'down'), /^Cúi/);
    assert.match(instruction({ pose_ok: true, observation_status: 'STABILIZING' }, 'up'), /^Đúng góc/);
    assert.match(instruction({ quality_ok: false, quality_instruction: 'Image too blurry' }, 'up'), /^Ảnh chưa đạt/);
    assert.match(instruction({ instruction: 'Pose tracking quality checks passed.' }, 'frontal'), /^Nhìn thẳng/);
    assert.match(instruction({ instruction: 'Internal tracking fallback text' }, 'up'), /^Ngẩng/);
});

test('Admin next-pose text uses the same count that advances its guide', () => {
    const js = read('public/js/face_enrollment.js');
    assert.match(js, /const expected = poses\[captured\]\?\.label[\s\S]*?if \(payload\.auto_captured\)[\s\S]*?\$\{expected\}/);
    assert.match(js, /mode === 'AUTO' \? 500 : 150/);
});

test('kiosk ignores expired pose measurements even when they say hold', () => {
    const vm = require('node:vm');
    const sandbox = { window: {} };
    vm.runInNewContext(read('public/js/face_pose_guidance.js'), sandbox);
    const { kioskInstruction } = sandbox.window.AI1PoseGuidance;
    assert.match(kioskInstruction({ observation_age_ms: 1000, pose_ok: true }, 'up'), /^Ngẩng/);
    assert.match(kioskInstruction({ observation_age_ms: 650, pose_ok: true }, 'down', 200), /^Cúi/);
    assert.match(kioskInstruction({ observation_age_ms: 100, pose_ok: true }, 'up'), /^Đúng góc/);
    assert.match(kioskInstruction({ observation_age_ms: 100, feedback_code: 'CAPTURED', pose_ok: true }, 'down'), /^Cúi/);
    assert.match(kioskInstruction({ feedback_code: 'NO_FRAME' }, 'up'), /^Đang chờ ảnh mới/);
});

test('camera preview and active enrollment status release the PHP session before I/O', () => {
    assert.match(read('Controller/KioskController.php'),
        /function cameraFrame\(\)[\s\S]*?requireKioskAccess\(\)[\s\S]*?session_write_close\(\)[\s\S]*?captureJpeg\(\)/);
    assert.match(read('Controller/FaceEnrollmentController.php'),
        /function deviceStatus\(\)[\s\S]*?requireAdmin\(\)[\s\S]*?session_write_close\(\)[\s\S]*?enrollmentSessionStatus\(/);
});
