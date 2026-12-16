'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const enrollmentScript = fs.readFileSync(path.join(__dirname,'../public/js/face_enrollment.js'),'utf8');

function fixture(options = {}) {
    const bySelector = new Map();
    const elem = (selector) => {
        if (!bySelector.has(selector)) {
            const handlers = {};
            bySelector.set(selector, {
                handlers, dataset: {}, children: [], open: false, hidden: false, value: '',
                querySelector: elem, querySelectorAll: () => [], closest: elem,
                addEventListener: (type, fn) => { handlers[type] = fn; },
                showModal() { this.open = true; },
                close() { this.open = false; },
                classList: {toggle(){},add(){},remove(){}},
            });
        }
        return bySelector.get(selector);
    };
    const dialog=elem('[data-face-enrollment]');
    dialog.dataset={employeeId:'23',csrf:'fixture-csrf',deviceId:'4',faceCount:'0'};
    elem('[data-face-mode]').value='AUTO';
    elem('[data-face-device]').value='7';
    const requests=[], popups=[];
    const window={
        confirm: () => true, addEventListener(){}, setInterval: () => 1, clearInterval(){},
        open(url,name) {
            const p={url,name,closed:false,close(){this.closed=true;}};
            popups.push(p);
            return options.popupBlocked ? null : p;
        },
    };
    const fetch=async (url, init) => {
        requests.push([url,init.body]);
        const starting=url.includes('action=face_enrollment_start');
        const failed=starting && options.failStart;
        return {ok:!failed,json:async ()=>failed
            ? {success:false,message:'Camera chưa sẵn sàng.'}
            : starting ? {success:true,device_id:7}
            : {success:true,state:'IDLE'}};
    };
    vm.runInNewContext(enrollmentScript,{document:{querySelector:elem},window,fetch,URLSearchParams,encodeURIComponent,setTimeout});
    return {elem,dialog,requests,popups};
}

test('setup opens without starting a capture, then the chosen MANUAL mode reaches Kiosk', async () => {
    const x=fixture();
    x.elem('[data-face-start]').handlers.click();
    assert.equal(x.dialog.open,true);
    assert.equal(x.popups.length,0);
    assert.equal(x.requests.filter(([url])=>url.includes('action=face_enrollment_start')).length,0);
    x.elem('[data-face-mode]').value='MANUAL';
    await x.elem('[data-face-begin]').handlers.click();
    const start=x.requests.find(([url])=>url.includes('action=face_enrollment_start'));
    assert.equal(start[1].get('mode'),'MANUAL');
    assert.equal(start[1].get('device_id'),'7');
    assert.equal(start[1].get('_csrf_token'),'fixture-csrf');
    assert.match(x.popups[0].location,/device_id=7/);
    assert.equal(x.elem('[data-face-mode]').disabled,true);
});

test('blocked popup still offers a link to the exact Kiosk device', async () => {
    const x=fixture({popupBlocked:true});
    x.elem('[data-face-start]').handlers.click();
    await x.elem('[data-face-begin]').handlers.click();
    const link=x.elem('[data-face-terminal-link]');
    assert.equal(link.hidden,false);
    assert.match(link.href,/action=man-hinh-cham-cong&device_id=7/);
});

test('camera startup error is visible in the dialog, with a retry instead of discarding setup', async () => {
    const x=fixture({failStart:true});
    x.elem('[data-face-start]').handlers.click();
    await x.elem('[data-face-begin]').handlers.click();
    assert.equal(x.dialog.open,true);
    assert.equal(x.elem('[data-face-begin]').disabled,false);
    assert.equal(x.elem('[data-face-begin]').hidden,false);
    assert.equal(x.elem('[data-face-feedback]').textContent,'Camera chưa sẵn sàng.');
    assert.equal(x.popups[0].closed,true);
});
