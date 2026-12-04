(() => {
  const normalize = (value) => String(value || '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/[đĐ]/g, 'd')
    .toLocaleLowerCase('vi')
    .trim();

  const employeeSearch = document.getElementById('shift-employee-search');
  const employeeSelect = document.getElementById('shift-employee');
  if (employeeSearch && employeeSelect && !employeeSelect.disabled) {
    employeeSearch.addEventListener('input', () => {
      const query = normalize(employeeSearch.value);
      Array.from(employeeSelect.options).forEach((option) => {
        if (!option.value) {
          option.hidden = false;
          return;
        }
        option.hidden = Boolean(query)
          && !option.selected
          && !normalize(option.textContent).includes(query);
      });
    });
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
