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
    assert.match(js, /AI1PoseGuidance\.instruction\(/);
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