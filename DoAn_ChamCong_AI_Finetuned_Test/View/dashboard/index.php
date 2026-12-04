<?php
require __DIR__ . '/../layouts/header.php';
$h = static fn(mixed $value): string => htmlspecialchars((string)($value ?? ''), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
$summary = $dashboard['summary'];
$attendance = $dashboard['attendance'];
$weekly = $dashboard['weekly'];
$dateLabel = (new DateTimeImmutable($dashboard['date']))->format('d/m/Y');
$weeklyMax = 1;
foreach ($weekly as $day) {
    $weeklyMax = max($weeklyMax, (int)$day['check_in'], (int)$day['check_out']);
}
?>
<main class="page-container dashboard-page">
    <h1 class="visually-hidden">Tổng quan</h1>
    <?php if ($error !== null): ?><div class="notice notice--error" role="alert"><?= $h($error) ?></div><?php endif; ?>
    <section class="workspace dashboard-workspace" aria-label="Tổng quan chấm công">
        <div class="workspace-date"><time datetime="<?= $h($dashboard['date']) ?>"><?= $h($dateLabel) ?></time></div>
        <div class="workspace-status-strip" aria-label="Thống kê chấm công">
            <div><span>Được phân ca</span><strong><?= (int)$summary['assigned_today'] ?></strong></div>
            <div><span>Đúng giờ</span><strong><?= (int)$summary['on_time'] ?></strong></div>
            <div><span>Đi trễ</span><strong><?= (int)$summary['late'] ?></strong></div>
            <div><span>Về sớm</span><strong><?= (int)$summary['early'] ?></strong></div>
            <div><span>Thiếu lượt đã đến hạn</span><strong><?= (int)$summary['missing_due'] ?></strong></div>
        </div>

        <section class="workspace-section" aria-labelledby="today-attendance-title">
            <div class="workspace-section-heading"><h2 id="today-attendance-title">Chấm công hôm nay</h2></div>
            <div class="table-scroll"><table class="employee-table data-table dashboard-attendance-table">
                <caption class="visually-hidden">Chấm công nhân viên ngày <?= $h($dateLabel) ?></caption>
                <thead><tr><th>Mã NV</th><th>Họ tên</th><th>Ca</th><th>Giờ vào</th><th>Giờ ra</th><th>Trạng thái vào</th><th>Trạng thái ra</th></tr></thead>
                <tbody><?php if ($attendance === []): ?><tr><td colspan="7"><div class="empty-state">Chưa có nhân viên để hiển thị.</div></td></tr><?php else: foreach ($attendance as $row): $employeeId = (int)$row['MaNV']; ?>
                    <tr>
                        <td><span class="employee-code">NV<?= str_pad((string)$employeeId, 3, '0', STR_PAD_LEFT) ?></span></td>
                        <td><?= $h($row['HoTen']) ?></td>
                        <td><?= $h($row['TenCaDisplay']) ?><?php if (!empty($row['Timeline'])): ?><div class="work-session-timeline dashboard-session-timeline"><?php foreach ($row['Timeline'] as $item): ?><span class="<?= ($item['type'] ?? '') === 'TANG_CA' ? 'is-overtime' : ((($item['type'] ?? '') === 'BREAK') ? 'is-break' : '') ?>"><?= $h($item['name'] ?: (($item['type'] ?? '') === 'TANG_CA' ? 'Tăng ca' : 'Ca thường')) ?> · <?= $h($item['start']->format('H:i')) ?>–<?= $h($item['end']->format('H:i')) ?></span><?php endforeach; ?></div><?php elseif (($row['ThoiGianCa'] ?? '--') !== '--'): ?><small class="dashboard-table-subtext"><?= $h($row['ThoiGianCa']) ?></small><?php endif; ?></td>
                        <td class="dashboard-time"><?= $h($row['GioVaoDisplay']) ?></td><td class="dashboard-time"><?= $h($row['GioRaDisplay']) ?></td>
                        <td><span class="dashboard-badge"><?= $h($row['TrangThaiVao']) ?></span></td><td><span class="dashboard-badge"><?= $h($row['TrangThaiRa']) ?></span></td>
                    </tr>
                <?php endforeach; endif; ?></tbody>
            </table></div>
        </section>

        <section class="workspace-section" aria-labelledby="weekly-title">
            <div class="workspace-section-heading"><h2 id="weekly-title">Hoạt động 7 ngày</h2></div>
            <div class="dashboard-chart-body">
                <div class="dashboard-weekly-chart" role="img" aria-label="Biểu đồ lượt vào và ra trong 7 ngày gần nhất">
                    <?php foreach ($weekly as $day): ?>
                        <?php $inHeight = max(3, (int)round((int)$day['check_in'] / $weeklyMax * 100)); $outHeight = max(3, (int)round((int)$day['check_out'] / $weeklyMax * 100)); ?>
                        <div class="dashboard-weekly-day"><div class="dashboard-weekly-bars"><span class="dashboard-weekly-bar dashboard-weekly-bar--in" style="height: <?= $inHeight ?>%" title="Người vào: <?= (int)$day['check_in'] ?>"></span><span class="dashboard-weekly-bar dashboard-weekly-bar--out" style="height: <?= $outHeight ?>%" title="Người ra: <?= (int)$day['check_out'] ?>"></span></div><span class="dashboard-weekly-label"><?= $h($day['label']) ?></span><small><?= $h(substr($day['date'], 5)) ?></small></div>
                    <?php endforeach; ?>
                </div>
                <div class="dashboard-weekly-legend"><span><i class="dashboard-weekly-bar--in"></i>Người vào</span><span><i class="dashboard-weekly-bar--out"></i>Người ra</span></div>
            </section>
        </section>
    </section>
</main>
<?php require __DIR__ . '/../layouts/footer.php'; ?>

