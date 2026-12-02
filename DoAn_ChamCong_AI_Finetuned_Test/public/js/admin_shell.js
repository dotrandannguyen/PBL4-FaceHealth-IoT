(() => {
  const shell = document.getElementById('admin-shell');
  const collapseButton = document.getElementById('sidebar-collapse-button');
  const mobileButton = document.getElementById('mobile-menu-button');
  const overlay = document.getElementById('sidebar-overlay');
  if (!shell || !collapseButton || !mobileButton || !overlay) return;

  const setCollapsed = (collapsed) => {
    shell.classList.toggle('is-collapsed', collapsed);
    collapseButton.setAttribute('aria-expanded', String(!collapsed));
    collapseButton.setAttribute('aria-label', collapsed ? 'Mở rộng thanh điều hướng' : 'Thu gọn thanh điều hướng');
    collapseButton.title = collapsed ? 'Mở rộng menu' : 'Thu gọn menu';
    try { localStorage.setItem('pbl4-sidebar-collapsed', collapsed ? '1' : '0'); } catch (_) {}
  };
  const closeMobile = () => {
    shell.classList.remove('is-mobile-open');
    mobileButton.setAttribute('aria-expanded', 'false');
    document.body.classList.remove('sidebar-mobile-open');
  };
  const openMobile = () => {
    shell.classList.add('is-mobile-open');
    mobileButton.setAttribute('aria-expanded', 'true');
    document.body.classList.add('sidebar-mobile-open');
  };

  try { setCollapsed(localStorage.getItem('pbl4-sidebar-collapsed') === '1'); } catch (_) {}
  collapseButton.addEventListener('click', () => setCollapsed(!shell.classList.contains('is-collapsed')));
  mobileButton.addEventListener('click', () => shell.classList.contains('is-mobile-open') ? closeMobile() : openMobile());
  overlay.addEventListener('click', closeMobile);
  shell.querySelectorAll('.sidebar-link').forEach((link) => link.addEventListener('click', closeMobile));
  document.addEventListener('keydown', (event) => { if (event.key === 'Escape') closeMobile(); });
  window.addEventListener('resize', () => { if (window.innerWidth > 800) closeMobile(); });
})();