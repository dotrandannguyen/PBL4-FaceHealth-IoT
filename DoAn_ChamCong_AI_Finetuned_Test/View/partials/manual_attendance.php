<?php
$manualId = !empty($row['MaPhien']) ? (int)$row['MaPhien'] : null;
$manualStart = (string)($row['DuKienVao'] ?? '');
$manualEnd = (string)($row['DuKienRa'] ?? '');
$manualKind = !$manualId && empty($row['GioVao']) && empty($row['GioRa']) && $manualStart <= $manualNow ? 'in'
    : ($manualId && !empty($row['GioVao']) && empty($row['GioRa']) && $manualEnd !== '' && $manualEnd <= $manualNow ? 'out' : null);
?>
<?php if ($manualKind !== null && $manualStart !== ''): ?>
<details class="manual-attendance-action">
    <summary class="button button--secondary button--small">Bổ sung chấm công</summary>
    <form method="post" action="/?action=attendance_manual">
        <input type="hidden" name="_csrf_token" value="<?= $h($manualCsrf) ?>">
        <input type="hidden" name="employee" value="<?= $id ?>">
        <input type="hidden" name="session" value="<?= $h($manualId) ?>">
        <input type="hidden" name="planned_start" value="<?= $h($manualStart) ?>">
        <input type="hidden" name="kind" value="<?= $h($manualKind) ?>">
        <div class="form-field">
            <label for="manual-time-<?= $manualRowKey ?>"><?= $manualKind === 'in' ? 'Giờ vào thực tế' : 'Giờ ra thực tế' ?></label>
            <input id="manual-time-<?= $manualRowKey ?>" type="datetime-local" name="time"
                value="<?= $h(substr(str_replace(' ', 'T', $manualKind === 'in' ? $manualStart : $manualEnd),0,16)) ?>"
                max="<?= $h(substr(str_replace(' ', 'T', $manualNow),0,16)) ?>" required>
        </div>
        <div class="form-field">
            <label for="manual-reason-<?= $manualRowKey ?>">Lý do</label>
            <textarea id="manual-reason-<?= $manualRowKey ?>" name="reason" rows="2" minlength="3" maxlength="240" required></textarea>
        </div>
        <button class="button button--primary button--small" type="submit">Lưu lượt <?= $manualKind === 'in' ? 'vào' : 'ra' ?></button>
    </form>
</details>
<?php else: ?>—<?php endif; ?>
