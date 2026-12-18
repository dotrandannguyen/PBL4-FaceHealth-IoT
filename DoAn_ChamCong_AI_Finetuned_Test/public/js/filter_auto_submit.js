(() => {
  for (const form of document.querySelectorAll('form[data-auto-filter]')) {
    if (form.method.toLowerCase() !== 'get') continue;
    let timer;
    const submit = () => {
      clearTimeout(timer);
      const from = form.elements.namedItem('from_date')?.value;
      const to = form.elements.namedItem('to_date')?.value;
      if (from && to && from > to) return;
      if (form.checkValidity()) form.requestSubmit();
    };
    form.addEventListener('change', (event) => {
      if (event.target.matches('select')) submit();
      if (event.target.matches('input[type="date"], input[type="month"]')) {
        clearTimeout(timer);
        timer = setTimeout(submit, 400);
      }
    });
    form.addEventListener('input', (event) => {
      if (!event.target.matches('input[type="search"]') || event.isComposing) return;
      clearTimeout(timer);
      timer = setTimeout(submit, 900);
    });
    form.addEventListener('submit', () => clearTimeout(timer));
  }
})();
