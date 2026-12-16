(() => {

  // Keep the normal link as a fallback if native dialogs are unavailable.
  const quickAdd = document.getElementById('shift-quick-add');
  if (quickAdd && typeof quickAdd.showModal === 'function') {
    const employee = document.getElementById('shift-quick-employee-id');
    const day = document.getElementById('shift-quick-date');
    const employeeLabel = document.getElementById('shift-quick-employee-label');
    const dayLabel = document.getElementById('shift-quick-date-label');
    const choice = document.getElementById('shift-quick-choice');
    const cancel = document.getElementById('shift-quick-cancel');
    let opener = null;
    document.addEventListener('click', (event) => {
      const link = event.target instanceof Element ? event.target.closest('[data-shift-add]') : null;
      if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      if (!employee || !day || !employeeLabel || !dayLabel || !choice || !cancel) return;
      employee.value = link.dataset.employeeId;
      day.value = link.dataset.workDate;
      employeeLabel.textContent = link.dataset.employeeName;
      dayLabel.textContent = link.dataset.workLabel;
      choice.value = '';
      if (!quickAdd.open) quickAdd.showModal();
      opener = link;
      event.preventDefault();
      (choice.disabled ? cancel : choice).focus();
    });
    cancel?.addEventListener('click', () => quickAdd.close());
    quickAdd.addEventListener('close', () => opener?.focus());
  }

  const normalize = (value) => String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[đĐ]/g, 'd')
    .toLocaleLowerCase('vi')
    .trim();

  const employeeSearch = document.getElementById('shift-employee-search');
  const employeeSelect = document.getElementById('shift-employee');
  const employeeFilter = document.getElementById('shift-employee-filter');
  const employeeEmpty = document.getElementById('shift-employee-filter-empty');
  if (employeeSearch && employeeSelect && employeeFilter && !employeeSelect.disabled) {
    const options = Array.from(employeeSelect.options);
    const filterEmployees = () => {
      const selected = employeeSelect.value;
      const query = normalize(employeeSearch.value);
      const matches = new Set(options.filter((option) => option.value && normalize(option.textContent).includes(query)));
      const shown = options.filter((option) => !option.value || option.value === selected || matches.has(option));
      // Keep the selected employee across filtering, and let the browser handle keyboard and validation.
      employeeSelect.replaceChildren(...shown);
      employeeSelect.value = selected;
      if (employeeEmpty) employeeEmpty.hidden = !query || matches.size !== 0;
    };
    employeeFilter.hidden = false;
    employeeSearch.addEventListener('input', filterEmployees);
  }

  const copyForm = document.getElementById('shift-copy-preview-form');
  const copyPreview = document.getElementById('shift-copy-preview');
  const sourceWeek = document.getElementById('source-week');
  const targetWeek = document.getElementById('target-week');
  if (copyForm && sourceWeek && targetWeek) {
    const validateWeeks = (suggestNext = false) => {
      const day = new Date(sourceWeek.value ? sourceWeek.value + 'T00:00:00Z' : NaN);
      const parsed = !Number.isNaN(day.valueOf());
      const monday = parsed && day.getUTCDay() === 1;
      sourceWeek.setCustomValidity(parsed && !monday ? 'Chọn ngày thứ Hai của tuần nguồn.' : '');
      if (!monday) {
        targetWeek.setCustomValidity('');
        return;
      }
      day.setUTCDate(day.getUTCDate() + 7);
      const next = day.toISOString().slice(0, 10);
      if (suggestNext) targetWeek.value = next;
      targetWeek.setCustomValidity(targetWeek.value && targetWeek.value !== next ? 'Tuần đích phải là tuần ngay sau tuần nguồn.' : '');
    };
    const updateCopyPreview = (suggestNext = false) => {
      validateWeeks(suggestNext);
      if (copyPreview) {
        copyPreview.hidden = sourceWeek.value !== sourceWeek.defaultValue || targetWeek.value !== targetWeek.defaultValue;
      }
    };
    sourceWeek.addEventListener('input', () => updateCopyPreview());
    sourceWeek.addEventListener('change', () => updateCopyPreview(true));
    targetWeek.addEventListener('input', () => updateCopyPreview());
    updateCopyPreview();
  }

  const bulkSearch = document.getElementById('bulk-employee-search');
  const optionList = document.getElementById('bulk-employee-options');
  if (!bulkSearch || !optionList) return;

  const rows = Array.from(optionList.querySelectorAll('[data-employee-option]'));
  const count = document.getElementById('bulk-selected-count');
  const empty = document.getElementById('bulk-employee-no-results');
  const selectedVisibleRows = () => rows.filter((row) => !row.hidden);

  const updateCount = () => {
    const selected = rows.filter((row) => row.querySelector('input[type="checkbox"]')?.checked).length;
    if (count) count.textContent = `Đã chọn ${selected} / ${rows.length} nhân viên`;
  };

  const filterRows = () => {
    const query = normalize(bulkSearch.value);
    let visible = 0;
    rows.forEach((row) => {
      row.hidden = Boolean(query) && !normalize(row.textContent).includes(query);
      if (!row.hidden) visible += 1;
    });
    if (empty) empty.hidden = visible !== 0;
  };

  bulkSearch.addEventListener('input', () => {
    filterRows();
    updateCount();
  });
  optionList.addEventListener('change', (event) => {
    if (event.target instanceof HTMLInputElement && event.target.matches('input[type="checkbox"]')) {
      updateCount();
    }
  });

  document.getElementById('bulk-select-filtered')?.addEventListener('click', () => {
    selectedVisibleRows().forEach((row) => {
      const checkbox = row.querySelector('input[type="checkbox"]');
      if (checkbox) checkbox.checked = true;
    });
    updateCount();
  });
  document.getElementById('bulk-clear-filtered')?.addEventListener('click', () => {
    selectedVisibleRows().forEach((row) => {
      const checkbox = row.querySelector('input[type="checkbox"]');
      if (checkbox) checkbox.checked = false;
    });
    updateCount();
  });

  filterRows();
  updateCount();
})();
