<?php
require __DIR__ . '/../layouts/header.php';
$h = static fn(mixed $value): string => htmlspecialchars((string)($value ?? ''), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
$summary = $dashboard['summary'];
$attendance = $dashboard['attendance'];
$weekly = $dashboard['weekly'];
$dateLabel = (new DateTimeImmutable($dashboard['date']))->format('d/m/Y');
$badgeTone = static function (?string $text): string {
    $t = mb_strtolower(trim((string)$text), 'UTF-8');
    return match (true) {
        $t === '' || $t === '--' || $t === '—' => 'empty',
        str_contains($t, 'trễ'), str_contains($t, 'sớm') => 'warning',
        str_contains($t, 'vắng'), str_contains($t, 'thiếu'), str_contains($t, 'quên') => 'danger',
        str_contains($t, 'đúng'), str_contains($t, 'đã vào'), str_contains($t, 'đã ra'), str_contains($t, 'hoàn thành') => 'success',
        str_contains($t, 'đang') => 'info',
        default => 'neutral',
    };
};
$initial = static function (?string $name): string {
    $parts = preg_split('/\s+/u', trim((string)$name)) ?: [];
    $last = (string)end($parts);
    return $last === '' ? '?' : mb_strtoupper(mb_substr($last, 0, 1, 'UTF-8'), 'UTF-8');
};
$assigned = (int)$summary['assigned_today'];
$kpis = [
    ['label' => 'Có ca hôm nay', 'value' => $assigned, 'tone' => 'neutral'],
    ['label' => 'Đúng giờ', 'value' => (int)$summary['on_time'], 'tone' => 'green'],
    ['label' => 'Đi trễ / về sớm', 'value' => (int)$summary['late'] + (int)$summary['early'], 'tone' => 'amber'],
    ['label' => 'Chưa chấm công', 'value' => (int)$summary['missing_due'], 'tone' => 'red'],
];
// Only rows a manager needs to look at: people with a shift or a punch today.
$isBlank = static fn(?string $v): bool => in_array(trim((string)$v), ['', '--', '—'], true);
$noShiftRows = [];
$focusRows = [];
foreach ($attendance as $row) {
    $noShift = str_contains(mb_strtolower((string)$row['TenCaDisplay'], 'UTF-8'), 'chưa phân ca');
    if ($noShift && $isBlank($row['GioVaoDisplay']) && $isBlank($row['GioRaDisplay'])) { $noShiftRows[] = $row; } else { $focusRows[] = $row; }
}
$rank = ['danger' => 0, 'warning' => 1, 'info' => 2, 'neutral' => 3, 'empty' => 3, 'success' => 4];
usort($focusRows, static fn(array $x, array $y): int => min($rank[$badgeTone($x['TrangThaiVao'])], $rank[$badgeTone($x['TrangThaiRa'])]) <=> min($rank[$badgeTone($y['TrangThaiVao'])], $rank[$badgeTone($y['TrangThaiRa'])]));
$statusLabel = static function (?string $status, ?string $shift) use ($isBlank): string {
    $t = trim((string)$status);
    return ($isBlank($t) || $t === trim((string)$shift) || str_contains(mb_strtolower($t, 'UTF-8'), 'chưa phân ca')) ? '' : $t;
};
$weeklyMax = 1;
foreach ($weekly as $day) {
    $weeklyMax = max($weeklyMax, (int)$day['check_in'], (int)$day['check_out']);
}
?>
<main class="page-container dashboard-page">
    <section class="overview-banner" aria-labelledby="overview-title">
        <div>
            <time datetime="<?= $h($dashboard['date']) ?>"><?= $h($dateLabel) ?></time>
            <h1 id="overview-title">Tổng quan chấm công</h1>
        </div>
        <a class="button button--secondary overview-month-link" href="/?action=monthly_attendance">Xem công tháng <span aria-hidden="true">›</span></a>
    </section>
    <?php if ($error !== null): ?><div class="notice notice--error" role="alert"><?= $h($error) ?></div><?php endif; ?>
    <section class="workspace dashboard-workspace" aria-label="Tổng quan chấm công">
        <div class="kpi-grid" aria-label="Thống kê chấm công ngày <?= $h($dateLabel) ?>">
            <?php foreach ($kpis as $kpi): ?>
                <div class="kpi-card kpi-card--<?= $h($kpi['tone']) ?>"><span class="kpi-label"><?= $h($kpi['label']) ?></span><strong class="kpi-value"><?= (int)$kpi['value'] ?></strong></div>
            <?php endforeach; ?>
        </div>

        <section class="workspace-section" aria-labelledby="today-attendance-title">
            <div class="workspace-section-heading"><h2 id="today-attendance-title">Chấm công hôm nay</h2><a class="button button--secondary button--small" href="/?action=attendance">Xem lịch sử</a></div>
            <?php if ($focusRows === []): ?>
                <div class="empty-state dashboard-empty">
                    <?php if ($assigned === 0): ?>
                        <strong>Hôm nay chưa có ai được phân ca</strong>
                        <a class="button button--primary button--small" href="/?action=shifts&amp;tab=assignments">Phân ca</a>
                    <?php else: ?>
                        <strong>Chưa có lượt chấm công nào hôm nay</strong>
                    <?php endif; ?>
                </div>
            <?php else: ?>
            <div class="table-scroll"><table class="employee-table data-table dashboard-attendance-table">
                <caption class="visually-hidden">Chấm công nhân viên ngày <?= $h($dateLabel) ?></caption>
                <thead><tr><th>Nhân viên</th><th>Ca</th><th>Vào</th><th>Ra</th></tr></thead>
                <tbody><?php foreach ($focusRows as $row): $inLabel = $statusLabel($row['TrangThaiVao'], $row['TenCaDisplay']); $outLabel = $statusLabel($row['TrangThaiRa'], $row['TenCaDisplay']); ?>
                    <tr>
                        <td data-label="Nhân viên"><span class="person-cell"><span class="person-avatar" aria-hidden="true"><?= $h($initial($row['HoTen'])) ?></span><span><?= $h($row['HoTen']) ?></span></span></td>
                        <td data-label="Ca"><?= $h($row['TenCaDisplay']) ?><?php if (($row['ThoiGianCa'] ?? '--') !== '--'): ?> <span class="muted-inline"><?= $h($row['ThoiGianCa']) ?></span><?php endif; ?></td>
                        <td data-label="Vào"><span class="dashboard-time"><?= $h($row['GioVaoDisplay']) ?></span><?php if ($inLabel !== ''): ?> <span class="status-text status-text--<?= $badgeTone($inLabel) ?>"><?= $h($inLabel) ?></span><?php endif; ?></td>
                        <td data-label="Ra"><span class="dashboard-time"><?= $h($row['GioRaDisplay']) ?></span><?php if ($outLabel !== ''): ?> <span class="status-text status-text--<?= $badgeTone($outLabel) ?>"><?= $h($outLabel) ?></span><?php endif; ?></td>
                    </tr>
                <?php endforeach; ?></tbody>
            </table></div>
            <?php endif; ?>
            <?php if ($noShiftRows !== [] && $focusRows !== []): ?>
                <p class="dashboard-footnote"><?= count($noShiftRows) ?> nhân viên chưa được phân ca hôm nay · <a class="text-action" href="/?action=shifts&amp;tab=assignments">Phân ca</a></p>
            <?php endif; ?>
        </section>

        <details class="dashboard-secondary workspace-section">
            <summary>Hoạt động 7 ngày</summary>
            <div class="dashboard-chart-body">
                <h2 class="visually-hidden" id="weekly-title">Lượt vào và ra trong 7 ngày gần nhất</h2>
                <div class="dashboard-weekly-chart" role="img" aria-label="Biểu đồ lượt vào và ra trong 7 ngày gần nhất">
                    <?php foreach ($weekly as $day): ?>
                        <?php $inHeight = max(3, (int)round((int)$day['check_in'] / $weeklyMax * 100)); $outHeight = max(3, (int)round((int)$day['check_out'] / $weeklyMax * 100)); ?>
                        <div class="dashboard-weekly-day"><div class="dashboard-weekly-bars"><span class="dashboard-weekly-bar dashboard-weekly-bar--in" style="height: <?= $inHeight ?>%" title="Người vào: <?= (int)$day['check_in'] ?>"></span><span class="dashboard-weekly-bar dashboard-weekly-bar--out" style="height: <?= $outHeight ?>%" title="Người ra: <?= (int)$day['check_out'] ?>"></span></div><span class="dashboard-weekly-label"><?= $h($day['label']) ?></span><small><?= $h(substr($day['date'], 5)) ?></small></div>
                    <?php endforeach; ?>
                </div>
                <div class="dashboard-weekly-legend"><span><i class="dashboard-weekly-bar--in"></i>Lượt vào</span><span><i class="dashboard-weekly-bar--out"></i>Lượt ra</span></div>
            </div>
        </details>
    </section>
</main>
<?php require __DIR__ . '/../layouts/footer.php'; ?>

