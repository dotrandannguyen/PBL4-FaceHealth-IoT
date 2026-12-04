<?php $evidenceExtra = isset($evidenceExtra) ? (string)$evidenceExtra : ''; ?>
<?php if ($evidenceAttendanceId !== null && $evidenceAttendanceId > 0): ?>
    <button
        class="evidence-thumbnail-button"
        type="button"
        data-evidence-open
        data-evidence-src="<?= $h($evidenceAction . '&id=' . $evidenceAttendanceId . $evidenceExtra) ?>"
        data-evidence-kind="<?= $h($evidenceKind) ?>"
        data-evidence-person="<?= $h($evidencePerson) ?>"
        data-evidence-title="<?= $h($evidenceTitle ?? $evidencePerson) ?>"
        data-evidence-code="<?= $h($evidenceCode) ?>"
        data-evidence-time="<?= $h($evidenceTime) ?>"
        data-evidence-detail="<?= $h($evidenceDetail ?? '') ?>"
        aria-label="Mở <?= $h($evidenceKind) ?> của <?= $h($evidencePerson) ?>"
    >
        <img class="evidence-thumbnail" src="<?= $h($evidenceAction . '&id=' . $evidenceAttendanceId . $evidenceExtra) ?>" alt="<?= $h($evidenceKind . ' của ' . $evidencePerson) ?>" loading="lazy" width="72" height="54">
    </button>
<?php else: ?>
    <span class="evidence-empty">--</span>
<?php endif; ?>
