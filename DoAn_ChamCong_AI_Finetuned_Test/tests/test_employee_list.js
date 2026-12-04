const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const control = (value = '') => ({
    value, hidden: false, disabled: false, textContent: '', listeners: {},
    addEventListener(type, callback) { this.listeners[type] = callback; },
    fire(type) { this.listeners[type](); },
});
const elements = {
    '#employee-search': control(),
    '#employee-status-filter': control('active'),
    '#employee-page-size': control('10'),
    '#visible-count': control(),
    '#empty-search': control(),
    '#employee-pagination': control(),
    '#employee-page-prev': control(),
    '#employee-page-next': control(),
    '#employee-page-summary': control(),
};
const rows = [
    { dataset: { status: 'active', search: 'TEST001 2 Nhân viên thử nghiệm A' }, hidden: false },
    { dataset: { status: 'active', search: 'TEST002 3 Nhân viên thử nghiệm B' }, hidden: false },
    { dataset: { status: 'inactive', search: 'NV004 4 Lê Cường' }, hidden: false },
];
const document = {
    querySelector: (selector) => elements[selector],
    querySelectorAll: (selector) => selector === '.employee-row' ? rows : [],
};
const script = fs.readFileSync(path.join(__dirname, '..', 'public', 'js', 'employees.js'), 'utf8');
vm.runInNewContext(script, { document, Set, Number, String });

assert.equal(elements['#visible-count'].textContent, '2');
assert.deepEqual(rows.map((row) => row.hidden), [false, false, true]);
elements['#employee-page-size'].value = '1';
elements['#employee-page-size'].fire('change');
assert.deepEqual(rows.map((row) => row.hidden), [false, true, true]);
assert.equal(elements['#employee-pagination'].hidden, false);
elements['#employee-page-next'].fire('click');
assert.deepEqual(rows.map((row) => row.hidden), [true, false, true]);
assert.equal(elements['#employee-page-next'].disabled, true);
elements['#employee-status-filter'].value = 'all';
elements['#employee-status-filter'].fire('change');
elements['#employee-search'].value = 'Cuong';
elements['#employee-search'].fire('input');
assert.deepEqual(rows.map((row) => row.hidden), [true, true, false]);
assert.equal(elements['#visible-count'].textContent, '1');
elements['#employee-search'].value = 'missing';
elements['#employee-search'].fire('input');
assert.equal(elements['#empty-search'].hidden, false);
assert.equal(elements['#employee-pagination'].hidden, true);
console.log('PASS: employee search, status, pagination, empty state');
