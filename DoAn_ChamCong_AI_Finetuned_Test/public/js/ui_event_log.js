(() => {
    // Keep browser-only actions visible without sending labels or field values.
    document.addEventListener('click', (event) => {
        const control = event.target?.closest?.(
            'button, a[href], [role="tab"], [role="button"], input[type="submit"], input[type="button"]'
        );
        if (!control || control.matches(':disabled, [aria-disabled="true"]')) return;
        if (control.tagName === 'A' && control.origin !== location.origin) return;
        const tab = control.matches('a, [role="tab"], [data-tab], [data-tab-target]');
        void fetch('/api/ui-event/' + (tab ? 'tab' : 'button'), {
            method: 'POST', keepalive: true, credentials: 'same-origin',
        }).catch(() => {});
    }, {capture: true});
})();
