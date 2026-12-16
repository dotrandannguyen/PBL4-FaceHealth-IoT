'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const read = (file) => fs.readFileSync(path.join(__dirname, '..', file), 'utf8');

test('employee form hides role and reveals password confirmation only for a new password', () => {
    const view = read('View/employees/form.php');
    const script = read('public/js/employee_form.js');
    const css = read('public/css/app.css');
    assert.doesNotMatch(view, /id="employee-role"|>Vai trò<|gán vai trò từ danh mục hệ thống/i);
    assert.match(view, /data-password-confirmation[^>]*data-has-error/);
    assert.doesNotMatch(view, /data-password-confirmation[^\n]*\? '' : 'hidden'/);
    assert.match(view, /\$needsPassword \|\| isset\(\$errors\['XacNhanMatKhau'\]\)/);
    assert.match(script, /confirmation\.setCustomValidity/);
    assert.match(view, /Để trống để giữ mật khẩu hiện tại/);
    assert.match(script, /password\.addEventListener\('input', updateConfirmationVisibility\)/);
    assert.match(script, /confirmation\.required = visible/);
    assert.match(css, /\.form-field\[hidden\]\s*\{\s*display:\s*none\s*!important/);
});

test('employee list keeps user tasks without exposing account names or face sample counts', () => {
    const view = read('View/employees/index.php');
    assert.match(view, /<th scope="col">Nhân viên<\/th>/);
    assert.match(view, /<th scope="col">Khuôn mặt<\/th>/);
    assert.doesNotMatch(view, /<th scope="col">Tài khoản<\/th>|Đã đăng ký · <\?= \$faceCount \?> mẫu/);
    assert.match(view, /Nghỉ việc/);
    assert.match(view, /Khôi phục/);
    assert.match(view, /Xóa vĩnh viễn/);
    assert.match(view, /Đăng ký khuôn mặt/);
});

test('employee face section uses plain language while keeping the real five-sample state', () => {
    const view = read('View/employees/form.php');
    assert.match(view, /\$faceRegistered = \$faceCount >= 5/);
    assert.match(view, /Đăng ký khuôn mặt/);
    assert.match(view, /Đã đăng ký/);
    assert.match(view, /Chưa đăng ký/);
    assert.doesNotMatch(view, /embedding Fine-tuned|ảnh đã lưu<\/p>|Mã mẫu/);
});

test('automatic kiosk shows success only after server confirms persisted attendance', () => {
    const script = read('public/js/man_hinh_cham_cong.js');
    assert.doesNotMatch(script, /CHỜ QUẢN TRỊ VIÊN XÁC NHẬN/);
    assert.match(script, /case 'SUCCESS'/);
    assert.match(script, /kiosk_record_attendance/);
    assert.match(script, /case 'SUCCESS':[^]*?finish\('success', 'Đã ghi nhận chấm công'/);
    assert.match(script, /case 'PRESENCE_HELD':\s*finish\('idle',/);
    assert.match(script, /if \(!autoPilot\) \{[^]*?finish\('preview',[^]*?return;\s*\}/);
});
