(() => {
  const annual = document.querySelector('#annual-form');
  if (annual) {
    annual.elements.employee.addEventListener('change', () => {
      const selected = annual.elements.employee.selectedOptions[0];
      annual.elements.hired_on.value = selected?.dataset.hiredOn || '';
      annual.elements.base_days.value = selected?.dataset.baseDays || '12';
      annual.elements.eligible_months.value = selected?.dataset.months || '';
      annual.elements.as_of.value = selected?.dataset.asOf || '';
    });
  }
  const form = document.querySelector('#request-form');
  if (form) {
    const type = form.elements.type, from = form.elements.from, to = form.elements.to;
    const shift = form.elements.shift_id, timeIn = form.elements.time_in, timeOut = form.elements.time_out;
    const send = document.querySelector('#send-request');
    const sync = () => {
      const isCorrection = type.value === 'correction';
      document.querySelector('#leave-start').hidden = isCorrection;
      document.querySelector('#leave-end').hidden = isCorrection;
      document.querySelector('#correction-times').hidden = !isCorrection;
      from.disabled = to.disabled = isCorrection;
      from.required = to.required = !isCorrection;
      send.disabled = isCorrection && !shift;
      if (shift) {
        shift.required = isCorrection;
        shift.disabled = !isCorrection;
        const selected = shift.selectedOptions[0];
        const existingIn = selected?.dataset.in || '';
        const existingOut = selected?.dataset.out || '';
        const available = isCorrection && Boolean(shift.value);
        timeIn.disabled = !available || Boolean(existingIn);
        timeOut.disabled = !available || Boolean(existingOut);
        timeIn.required = available && !existingIn && Boolean(existingOut);
        timeOut.required = available && Boolean(existingIn) && !existingOut;
        if (available) {
          document.querySelector('#existing-punches').textContent =
            'Đã ghi nhận: vào ' + (existingIn || '—') + ' · ra ' + (existingOut || '—');
        } else {
          document.querySelector('#existing-punches').textContent = 'Chọn ca để xem giờ đã ghi nhận.';
        }
      }
      to.min = from.value;
      if (from.value && (!to.value || to.value < from.value)) to.value = from.value;
    };
    type.addEventListener('change', sync);
    from.addEventListener('change', sync);
    shift?.addEventListener('change', () => {
      timeIn.value = timeOut.value = '';
      sync();
    });
    sync();
  }
  document.querySelectorAll('[data-confirm]').forEach(form => {
    form.addEventListener('submit', event => { if (!window.confirm(form.dataset.confirm)) event.preventDefault(); });
  });
})();
