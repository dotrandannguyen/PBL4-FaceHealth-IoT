'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const read = (rel) => fs.readFileSync(path.join(__dirname, '..', rel), 'utf8');
class Element {
    constructor(init = {}) {
        this.events = {};
        Object.assign(this, init);
    }
    addEventListener(type, handler) { this.events[type] = handler; }
    dispatch(type, event = {}) { this.events[type]?.(event); }
    setCustomValidity(message) { this.validityMessage = message; }
    focus() { this.focused = true; }
}
function run(rel, nodes, queries = {}) {
    const document = new Element({
        getElementById(id) { return nodes[id] ?? null; },
        querySelector(selector) { return queries[selector] ?? null; },
        querySelectorAll() { return []; },
    });
    vm.runInNewContext(read(rel), {document, Element}, {filename: rel});
    return document;
}

test('assignment has a real required select and distinct search with no-JS fallback', () => {
    const markup = read('View/shifts/index.php');
    assert.match(markup, /<select id="shift-employee" name="MaNV" required/);
    assert.match(markup, /<div id="shift-employee-filter" [^>]* hidden>/);
    assert.match(markup, /\$selectedEmployeeId === \(string\)\$id \? ' selected'/);
    assert.doesNotMatch(markup, /id="shift-employee-combobox"/);
    assert.doesNotMatch(markup, /selected disabled/);
    assert.match(markup, /id="shift-quick-choice"/);
});
test('optional search matches accents or employee code and keeps valid selected MaNV', () => {
    const input = new Element({value: ''});
    const filter = new Element({hidden: true});
    const empty = new Element({hidden: true});
    const options = [
        {value:'', textContent:'Choose'}, {value:'12', textContent:'NV012 · Đặng Anh'},
        {value:'35', textContent:'NV035 · Nguyễn Vân'}, {value:'87', textContent:'NV087 · Hồ Ngọc'},
    ];
    const select = new Element({
        options, value: '35',
        replaceChildren(...list) { this.options = list; this.value = ''; },
    });
    run('public/js/shift_assignment.js', {
        'shift-employee-search': input, 'shift-employee': select,
        'shift-employee-filter': filter, 'shift-employee-filter-empty': empty,
    });
    assert.equal(filter.hidden, false);
    input.value = 'dang'; input.dispatch('input');
    assert.deepEqual(select.options.map((option) => option.value), ['', '12', '35']);
    assert.equal(select.value, '35');
    select.value = '12';
    input.value = 'nv087'; input.dispatch('input');
    assert.deepEqual(select.options.map((option) => option.value), ['', '12', '87']);
    assert.equal(select.value, '12');
    input.value = 'not found'; input.dispatch('input');
    assert.equal(empty.hidden, false);
    input.value = ''; input.dispatch('input');
    assert.deepEqual(select.options, options);
});
test('copy week validates Monday and invalidates preview when dates change', () => {
    const source = new Element({value:'2026-12-14', defaultValue:'2026-12-14'});
    const target = new Element({value:'2026-12-21', defaultValue:'2026-12-21'});
    const preview = new Element({hidden:false});
    run('public/js/shift_assignment.js', {
        'shift-copy-preview-form': {}, 'shift-copy-preview': preview, 'source-week': source, 'target-week':target,
    });
    assert.equal(preview.hidden, false);
    source.value = '2026-12-15'; source.dispatch('input');
    assert.ok(source.validityMessage);
    assert.equal(preview.hidden, true);
    source.value = '2026-12-28'; source.dispatch('change');
    assert.equal(source.validityMessage, '');
    assert.equal(target.value, '2027-01-04');
    assert.equal(target.validityMessage, '');
    target.value = '2027-01-11'; target.dispatch('input');
    assert.ok(target.validityMessage);
    assert.equal(preview.hidden, true);
});
test('weekly quick add populates read-only fixture and restores focus on close', () => {
    const employee = new Element(), date = new Element(), employeeLabel = new Element(), dayLabel = new Element();
    const choice = new Element({value:'123'}), cancel = new Element();
    const dialog = new Element({open:false, showModal(){this.open = true;}, close(){this.open = false; this.dispatch('close');}});
    const document = run('public/js/shift_assignment.js', {
        'shift-quick-add': dialog, 'shift-quick-employee-id': employee,
        'shift-quick-date': date, 'shift-quick-employee-label': employeeLabel,
        'shift-quick-date-label': dayLabel, 'shift-quick-choice': choice, 'shift-quick-cancel': cancel,
    });
    const link = new Element({
        dataset: {employeeId:'35', workDate:'2026-12-17', employeeName:'Fixture', workLabel:'17/12/2026'},
        closest() { return this; },
    });
    const click = {target:link, button:0, preventDefault(){this.defaultPrevented = true;}};
    document.dispatch('click', click);
    assert.equal(dialog.open, true);
    assert.equal(click.defaultPrevented, true);
    assert.equal(employee.value, '35');
    assert.equal(date.value, '2026-12-17');
    assert.equal(employeeLabel.textContent, 'Fixture');
    assert.equal(dayLabel.textContent, '17/12/2026');
    assert.equal(choice.value, '');
    assert.equal(choice.focused, true);
    cancel.dispatch('click');
    assert.equal(dialog.open, false);
    assert.equal(link.focused, true);
});
test('employee password confirmation blocks mismatch and permits keeping an existing password', () => {
    const username = new Element({value:'fixture'});
    const password = new Element({value:'', dataset:{passwordRequired:'false', requiredForUsername:'false'}});
    const confirmation = new Element({value:''});
    const group = new Element({dataset:{hasError:'true', required:'true'}});
    run('public/js/employee_form.js', {
        'employee-username': username, 'employee-password':password, 'employee-password-confirm':confirmation,
    }, {'[data-password-confirmation]':group});
    assert.equal(password.required, false);
    assert.equal(confirmation.required, false);
    password.value = 'fixture8'; password.dispatch('input');
    assert.equal(confirmation.required, true);
    confirmation.value = 'not same'; confirmation.dispatch('input');
    assert.ok(confirmation.validityMessage);
    confirmation.value = 'fixture8'; confirmation.dispatch('input');
    assert.equal(confirmation.validityMessage, '');
    password.value = confirmation.value = ''; password.dispatch('input');
    assert.equal(confirmation.required, false);
});
