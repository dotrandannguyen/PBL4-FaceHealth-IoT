</div>
<?php if ($isAdminShell || $isEmployeeShell): ?>
</div>
</div>
<script src="/public/js/admin_shell.js?v=<?= $assetVersion('public/js/admin_shell.js') ?>" defer></script>
<?php endif; ?>
<script src="/public/js/employees.js?v=<?= $assetVersion('public/js/employees.js') ?>" defer></script>
<script src="/public/js/ui_event_log.js" defer></script>
<script src="/public/js/filter_auto_submit.js?v=<?= $assetVersion('public/js/filter_auto_submit.js') ?>" defer></script>
</body>
</html>
