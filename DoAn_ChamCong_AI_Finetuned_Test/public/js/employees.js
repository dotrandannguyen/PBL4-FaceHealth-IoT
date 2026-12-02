(() => {
    const input = document.querySelector('#employee-search');
    const statusFilter = document.querySelector('#employee-status-filter');
    const pageSizeSelect = document.querySelector('#employee-page-size');
    const rows = [...document.querySelectorAll('.employee-row')];
    const visibleCount = document.querySelector('#visible-count');
    const emptySearch = document.querySelector('#empty-search');
    const pagination = document.querySelector('#employee-pagination');
    const prev = document.querySelector('#employee-page-prev');
    const next = document.querySelector('#employee-page-next');
    const pageSummary = document.querySelector('#employee-page-summary');

    if (!input || !statusFilter || !pageSizeSelect || !visibleCount || !emptySearch || !pagination || !prev || !next || !pageSummary) return;

    const normalize = (value) => String(value)
        .toLocaleLowerCase('vi')
        .normalize('NFD')
        .replace(/\p{Diacritic}/gu, '')
        .trim();
    let page = 1;

    const render = () => {
        const query = normalize(input.value);
        const status = statusFilter.value;
        const pageSize = Number.parseInt(pageSizeSelect.value, 10) || 10;
        const matched = rows.filter((row) =>
            (status === 'all' || row.dataset.status === status)
            && normalize(row.dataset.search || '').includes(query)
        );
        const pageCount = Math.max(1, Math.ceil(matched.length / pageSize));
        page = Math.min(page, pageCount);
        const first = (page - 1) * pageSize;
        const shown = new Set(matched.slice(first, first + pageSize));
        rows.forEach((row) => { row.hidden = !shown.has(row); });
        visibleCount.textContent = String(matched.length);
        emptySearch.hidden = matched.length !== 0;
        pagination.hidden = matched.length <= pageSize;
        pageSummary.textContent = `Trang ${page}/${pageCount} · ${matched.length} nhân viên`;
        prev.disabled = page === 1;
        next.disabled = page === pageCount;
    };

    [input, statusFilter, pageSizeSelect].forEach((control) => {
        control.addEventListener(control === input ? 'input' : 'change', () => {
            page = 1;
            render();
        });
    });
    prev.addEventListener('click', () => { page -= 1; render(); });
    next.addEventListener('click', () => { page += 1; render(); });
    render();
})();
