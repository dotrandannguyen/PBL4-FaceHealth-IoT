<?php if (is_array($manualAuditEntry)): ?>
    <details class="manual-attendance-audit">
        <summary>Thủ công</summary>
        <div><strong>Tài khoản #<?= (int)($manualAuditEntry['actor_id'] ?? 0) ?></strong><br>
        <?= $h($manualAuditEntry['recorded_at'] ?? '') ?><br>
        <?= $h($manualAuditEntry['reason'] ?? '') ?></div>
    </details>
<?php endif; ?>
