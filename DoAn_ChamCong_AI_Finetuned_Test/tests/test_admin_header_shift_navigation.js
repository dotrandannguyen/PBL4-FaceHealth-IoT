'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const read = (relative) => fs.readFileSync(path.join(__dirname, '..', relative), 'utf8');

test('shift page separates assignment and shift management without duplicate tabs', () => {
    const view = read('View/shifts/index.php');
    const header = read('View/layouts/header.php');
    assert.equal(view.includes('workspace-tabs'), false);
    assert.equal(view.includes('Phân ca nhân viên | Ca làm việc'), false);
    assert.ok(view.includes("$shiftTab === 'assignments'"));
    assert.ok(view.includes("$shiftTab === 'shifts'"));
    assert.ok(view.includes('<h1 class="visually-hidden">'));
    assert.equal(view.includes('class="shift-page-title"'), false);
    assert.ok(view.includes('<h2 class="visually-hidden">Danh mục ca làm việc</h2>'));
    assert.ok(view.includes('<?= count($allShifts) ?> ca'));
    for (const route of ['action=assign_shift', 'action=bulk_assign_shift', 'action=copy_week_shifts',
        'action=unassign_shift', 'action=create_shift', 'action=update_shift', 'action=delete_shift']) {
        assert.ok(view.includes(route), route);
    }
    assert.ok(header.includes('href="/?action=shifts&amp;tab=shifts"'));
    assert.ok(header.includes('href="/?action=shifts&amp;tab=assignments"'));
});

test('admin identity and logout stay inside the sidebar footer', () => {
    const header = read('View/layouts/header.php');
    assert.equal(header.includes('topbar-breadcrumb'), false);
    assert.equal(header.includes('topbar-page-title'), false);
    assert.equal(header.includes('topbar-heading'), false);
    assert.ok(header.includes('<strong>Chấm công</strong>'));
    assert.equal(header.includes('PBL4</strong>'), false);
    assert.equal(header.includes('Môi trường thử nghiệm'), false);
    assert.equal((header.match(/Quản trị viên/g) || []).length, 1);
    assert.equal(header.includes('topbar-account'), false);
    const sidebarFooter = header.split('<div class="sidebar-bottom">')[1]?.split('</aside>')[0] || '';
    assert.ok(sidebarFooter.includes('Quản trị viên'));
    assert.ok(sidebarFooter.includes('action=logout'));
    assert.ok(sidebarFooter.includes('_csrf_token'));
    assert.equal(header.includes('PBL4 · CHẤM CÔNG'), false);
});

test('sidebar-selected admin pages keep duplicate titles visually hidden', () => {
    const monitoring = read('View/health/index.php');
    const employees = read('View/employees/index.php');
    const dashboard = read('View/dashboard/index.php');
    const attendance = read('View/attendance/index.php');
    assert.ok(monitoring.includes('<h1 class="visually-hidden" id="health-page-title">Sức khỏe</h1>'));
    assert.ok(employees.includes('<h1 class="visually-hidden" id="employee-list-title">'));
    assert.ok(dashboard.includes('<h1 class="visually-hidden">Tổng quan</h1>'));
    assert.ok(attendance.includes('<h1 class="visually-hidden" id="attendance-page-title">Chấm công</h1>'));
    assert.ok(attendance.includes('<h1 class="visually-hidden" id="attendance-page-title">Lịch sử quét thất bại</h1>'));
});
