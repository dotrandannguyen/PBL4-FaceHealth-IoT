<?php
require __DIR__ . '/../layouts/header.php';
$h = static fn(mixed $value): string => htmlspecialchars((string)($value ?? ''), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
$baseQuery = [
    'action' => 'monitoring',
    'from_date' => $filters['from_date'],
    'to_date' => $filters['to_date'],
    'employee_id' => $filters['employee_id'] ?? '',
    'keyword' => $filters['keyword'],
    'per_page' => $pageSize,
];
$healthPageUrl = static function (int $targetPage) use ($baseQuery): string {
    return '/?' . http_build_query($baseQuery + ['health_page' => $targetPage]);
};
?>
<main class="page-container">
    <section class="workspace" aria-label="Lịch sử sức khỏe nhân viên">
        <h1 class="visually-hidden" id="health-page-title">Sức khỏe</h1>
        <?php if ($error !== null): ?><div class="notice notice--error" role="alert"><?= $h($error) ?></div><?php endif; ?>
        <form class="workspace-filters" method="get" data-auto-filter action="/">
            <input type="hidden" name="action" value="monitoring">
            <div class="filter-grid monitoring-filter-grid">
                <div class="form-field"><label for="monitoring-from">Từ ngày</label><input id="monitoring-from" type="date" name="from_date" value="<?= $h($filters['from_date']) ?>"><?php if (isset($errors['from_date'])): ?><p class="field-error"><?= $h($errors['from_date']) ?></p><?php endif; ?></div>
                <div class="form-field"><label for="monitoring-to">Đến ngày</label><input id="monitoring-to" type="date" name="to_date" value="<?= $h($filters['to_date']) ?>"><?php if (isset($errors['to_date'])): ?><p class="field-error"><?= $h($errors['to_date']) ?></p><?php endif; ?></div>
                <div class="form-field">
                    <label for="monitoring-employee">Nhân viên</label>
                    <select id="monitoring-employee" name="employee_id">
                        <option value="">Tất cả nhân viên</option>
                        <?php foreach ($employees as $employee): $id = (int)$employee['MaNV']; ?>
                            <option value="<?= $id ?>" <?= (int)($filters['employee_id'] ?? 0) === $id ? 'selected' : '' ?>>NV<?= str_pad((string)$id, 3, '0', STR_PAD_LEFT) ?> · <?= $h($employee['HoTen']) ?></option>
                        <?php endforeach; ?>
                    </select>
                    <?php if (isset($errors['employee_id'])): ?><p class="field-error"><?= $h($errors['employee_id']) ?></p><?php endif; ?>
                </div>
                <div class="form-field"><label for="monitoring-keyword">Mã hoặc họ tên</label><input id="monitoring-keyword" type="search" name="keyword" maxlength="100" value="<?= $h($filters['keyword']) ?>" placeholder="Tìm mã hoặc họ tên"><?php if (isset($errors['keyword'])): ?><p class="field-error"><?= $h($errors['keyword']) ?></p><?php endif; ?></div>
                <div class="monitoring-filter-reset">
                    <noscript><button class="button button--primary button--small" type="submit">Lọc</button></noscript>
                    <a class="button button--secondary button--small" href="/?action=monitoring">Xóa lọc</a>
                </div>
            </div>
            <?php if (isset($errors['date_range'])): ?><p class="field-error" role="alert"><?= $h($errors['date_range']) ?></p><?php endif; ?>
            <div class="workspace-filter-actions monitoring-page-size-row">
                <label for="monitoring-page-size">Số dòng<select id="monitoring-page-size" name="per_page"><?php foreach ([5, 10, 20, 50] as $size): ?><option value="<?= $size ?>" <?= $size === $pageSize ? 'selected' : '' ?>><?= $size ?></option><?php endforeach; ?></select></label>

                <?php foreach ($healthPresets as $days => [$start, $end]):
                    $presetQuery = array_replace($baseQuery, ['from_date' => $start, 'to_date' => $end]);
                    $presetSelected = $filters['from_date'] === $start && $filters['to_date'] === $end;
                ?>
                    <a class="button <?= $presetSelected ? 'button--primary' : 'button--secondary' ?> button--small" href="<?= $h('/?' . http_build_query($presetQuery)) ?>" <?= $presetSelected ? 'aria-current="true"' : '' ?>><?= (int)$days ?> ngày</a>
                <?php endforeach; ?>
            </div>
        </form>

        <?php if ($error === null && $errors === []): ?>
            <?php require __DIR__ . '/admin_statistics.php'; ?>
        <?php endif; ?>
        <h2 class="health-section-title">Lịch sử sức khỏe</h2>
        <?php if ($healthRows === []): ?><?php if ($error === null): ?><div class="empty-state workspace-empty">Không có bản ghi trong khoảng thời gian đã chọn.</div><?php endif; ?><?php else: ?>
            <div class="table-scroll"><table class="employee-table data-table">
                <caption class="visually-hidden">Lịch sử sức khỏe</caption>
                <thead><tr><th>Mã NV</th><th>Họ tên</th><th>Nhịp tim</th><th>SpO₂</th><th>Trạng thái</th><th>Thời gian</th></tr></thead>
                <tbody><?php foreach ($healthRows as $record): $employeeId = (int)$record['MaNV']; $fatigueDisplay = match ((int)($record['MaBieuHien'] ?? 0)) {
                    1 => 'Bình thường',
                    2 => 'Mệt mỏi',
                    default => 'Chưa có kết quả',
                }; ?>
                    <tr><td data-label="Mã nhân viên"><span class="employee-code">NV<?= str_pad((string)$employeeId, 3, '0', STR_PAD_LEFT) ?></span></td><td data-label="Họ tên"><?= $h($record['HoTen']) ?></td><td data-label="Nhịp tim"><?= $record['NhipTim'] === null ? '--' : $h($record['NhipTim']) . ' bpm' ?></td><td data-label="SpO₂"><?= $record['SpO2'] === null ? '--' : $h($record['SpO2']) . ' %' ?></td><td data-label="Trạng thái"><?= $h($fatigueDisplay) ?></td><td data-label="Thời gian"><?= $record['ThoiGian'] === null ? '--' : $h((new DateTimeImmutable((string)$record['ThoiGian']))->format('d/m/Y H:i')) ?></td></tr>
                <?php endforeach; ?></tbody>
            </table></div>
            <?php if ($totalHealthPages > 1): ?><nav class="attendance-pagination" aria-label="Phân trang sức khỏe"><?php if ($healthPage > 1): ?><a class="button button--secondary button--small" href="<?= $h($healthPageUrl($healthPage - 1)) ?>">‹ Trước</a><?php endif; ?><span><?= (int)$healthPage ?> / <?= (int)$totalHealthPages ?></span><?php if ($healthPage < $totalHealthPages): ?><a class="button button--secondary button--small" href="<?= $h($healthPageUrl($healthPage + 1)) ?>">Sau ›</a><?php endif; ?></nav><?php endif; ?>
        <?php endif; ?>
    </section>
</main>
<?php require __DIR__ . '/../layouts/footer.php'; ?>

