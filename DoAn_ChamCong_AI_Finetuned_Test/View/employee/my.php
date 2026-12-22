<?php require __DIR__ . '/../layouts/header.php'; ?>
<?php
$h = static fn(mixed $value): string => htmlspecialchars((string)($value ?? ''), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
$profile = $profile ?? [];
$historyQuery = ['action' => 'my', 'tab' => 'history'] + (!empty($monthMode)
    ? ['month' => $selectedMonth]
    : ['from_date' => $fromDate, 'to_date' => $toDate]);
$pageUrl = static fn(int $targetPage): string => '/?' . http_build_query($historyQuery + ['page' => $targetPage]);
$checkIn = $today['attendance']['GioVao'] ?? null;
$checkOut = $today['attendance']['GioRa'] ?? null;
$myEmployeeId = (int)($profile['MaNV'] ?? 0);
$myEmployeeCode = 'NV' . str_pad((string)$myEmployeeId, 3, '0', STR_PAD_LEFT);
?>
<main class="page-container my-page">
    <?php if ($error !== null): ?><div class="notice notice--error" role="alert"><?= $h($error) ?></div><?php endif; ?>
    <section class="workspace" aria-label="Trang cá nhân">
        <?php if ($activeTab === 'today'):
            $todayStatus = $today['shift']['TrangThaiChung'] ?? $today['summary'];
        ?>
            <section class="my-today-overview" aria-label="Lịch và chấm công hôm nay">
                <section class="my-today-work-shift" aria-labelledby="my-today-shift-title">
                    <div class="my-today-work-shift-heading">
                        <h2 id="my-today-shift-title">Ca làm việc</h2>
                        <div class="my-today-work-shift-plan">
                            <strong><?= $h($today['shift']['TenCa'] ?? 'Chưa được phân ca') ?></strong>
                            <?php if ($today['shift'] !== null): ?><span><?= $h(substr((string)$today['shift']['GioBatDau'], 0, 5)) ?>–<?= $h(substr((string)$today['shift']['GioKetThuc'], 0, 5)) ?></span><?php endif; ?>
                        </div>
                    </div>
                    <?php if ($today['shift'] !== null || $today['attendance'] !== null): ?>
                        <table class="my-today-table" aria-labelledby="my-today-shift-title">
                            <thead>
                                <tr><th scope="col">Giờ vào</th><th scope="col">Giờ ra</th><th scope="col">Trạng thái chung</th></tr>
                            </thead>
                            <tbody>
                                <tr>
                                    <td><?= $checkIn ? $h((new DateTimeImmutable((string)$checkIn))->format('H:i')) : 'Chưa ghi nhận' ?><?php if ($checkIn): ?><small><?= $h($today['attendance']['TrangThaiVao'] ?? $today['statuses']['entry']) ?></small><?php endif; ?></td>
                                    <td><?= $checkOut ? $h((new DateTimeImmutable((string)$checkOut))->format('H:i')) : 'Chưa ghi nhận' ?><?php if ($checkOut): ?><small><?= $h($today['attendance']['TrangThaiRa'] ?? $today['statuses']['exit']) ?></small><?php endif; ?></td>
                                    <td><?= $h($todayStatus) ?></td>
                                </tr>
                            </tbody>
                        </table>
                    <?php endif; ?>
                </section>
            </section>
            <?php
            $todaySessions = $today['sessions'] ?? [];
            $singleSession = count($todaySessions) === 1 ? reset($todaySessions) : null;
            $singleTimeline = $singleSession['Timeline'] ?? [];
            // The headline already covers a single ordinary shift.
            $headlineCoversSession = $singleSession !== null
                && $today['shift'] !== null
                && $singleSession['TenCa'] === $today['shift']['TenCa']
                && count($singleTimeline) <= 1
                && !in_array($singleTimeline[0]['type'] ?? '', ['TANG_CA', 'BREAK'], true);
            ?>
            <?php if ($todaySessions !== [] && !$headlineCoversSession): ?><div class="my-work-session-list" aria-label="Các phiên làm việc hôm nay"><?php foreach ($todaySessions as $session): ?><div class="my-work-session-row"><strong><?= $h($session['TenCa'] ?: 'Phiên làm việc') ?></strong><span><?= $h($session['GioVao'] ? (new DateTimeImmutable((string)$session['GioVao']))->format('H:i:s') : '--') ?>–<?= $h($session['GioRa'] ? (new DateTimeImmutable((string)$session['GioRa']))->format('H:i:s') : '--') ?></span><span><?= $h($session['TrangThaiVao']) ?> · <?= $h($session['TrangThaiRa']) ?></span><div class="work-session-timeline"><?php foreach ($session['Timeline'] as $item): ?><span class="<?= ($item['type'] ?? '') === 'TANG_CA' ? 'is-overtime' : ((($item['type'] ?? '') === 'BREAK') ? 'is-break' : '') ?>"><?= $h($item['name'] ?: 'Ca') ?> · <?= $h($item['start']->format('H:i')) ?>–<?= $h($item['end']->format('H:i')) ?></span><?php endforeach; ?></div></div><?php endforeach; ?></div><?php endif; ?>
            <?php if ($today['attendance'] !== null): ?>
                <div class="my-today-evidence" aria-label="Ảnh chấm công hôm nay">
                    <div><span>Ảnh vào</span>
                        <?php
                        $evidenceAttendanceId = (int)$today['attendance']['MaCC'];
                        $evidenceExtra = ($today['attendance']['EvidenceSource'] ?? '') === 'session' ? '&source=session' : '';
                        $evidenceAction = '/?action=my_attendance_image_in';
                        $evidenceKind = 'Ảnh vào';
                        $evidencePerson = (string)($profile['HoTen'] ?? '');
                        $evidenceCode = $myEmployeeCode;
                        $evidenceTime = $checkIn ? (new DateTimeImmutable((string)$checkIn))->format('d/m/Y H:i:s') : '';
                        if ((int)$today['attendance']['HasImageIn'] === 1) {
                            require __DIR__ . '/../partials/evidence_thumbnail.php';
                        } else { echo '<span class="evidence-empty">--</span>'; }
                        ?>
                    </div>
                    <div><span>Ảnh ra</span>
                        <?php
                        $evidenceAction = '/?action=my_attendance_image_out';
                        $evidenceKind = 'Ảnh ra';
                        $evidenceTime = $checkOut ? (new DateTimeImmutable((string)$checkOut))->format('d/m/Y H:i:s') : '';
                        if ((int)$today['attendance']['HasImageOut'] === 1) {
                            require __DIR__ . '/../partials/evidence_thumbnail.php';
                        } else { echo '<span class="evidence-empty">--</span>'; }
                        ?>
                    </div>
                </div>
            <?php endif; ?>
        <?php elseif ($activeTab === 'history'): ?>
            <section class="my-month-summary" aria-labelledby="my-month-title">
                <form class="my-month-filter" method="get" data-auto-filter action="/">
                    <h2 id="my-month-title">Tổng hợp công theo tháng</h2>
                    <input type="hidden" name="action" value="my"><input type="hidden" name="tab" value="history">
                    <label for="my-work-month">Tháng/Năm
                        <input id="my-work-month" type="month" name="month" value="<?= $h($selectedMonth ?? '') ?>" required>
                    </label>
                    <noscript><button class="button button--primary button--small" type="submit">Xem tháng</button></noscript>
                </form>
                <?php if (isset($monthlySummary)): ?>
                    <dl class="my-month-totals">
                        <div><dt>Ngày công</dt><dd><?= (int)$monthlySummary['work_days'] ?></dd></div>
                        <div><dt>Giờ làm</dt><dd><?= $h(MonthlyAttendanceSummary::formatDuration($monthlySummary['worked_seconds'])) ?></dd></div>
                        <div><dt>Tăng ca</dt><dd><?= $h(MonthlyAttendanceSummary::formatDuration($monthlySummary['overtime_seconds'])) ?></dd></div>
                        <div><dt>Đi trễ</dt><dd><?= (int)$monthlySummary['late'] ?> lượt</dd></div>
                        <div><dt>Nghỉ chung</dt><dd><?= (int)$monthlySummary['holidays'] ?> ngày</dd></div>
                        <div><dt>Nghỉ phép</dt><dd><?= (int)$monthlySummary['leave_days'] ?> ngày</dd></div>
                        <div><dt>Vắng ca</dt><dd><?= (int)$monthlySummary['absent'] ?> ca</dd></div>
                    </dl>
                <?php endif; ?>
            </section>
            <details class="my-history-date-options" <?= isset($monthMode) && !$monthMode ? 'open' : '' ?>>
                <summary>Lọc theo khoảng ngày</summary>
            <form class="workspace-filters my-date-filter" method="get" data-auto-filter action="/">
                <input type="hidden" name="action" value="my"><input type="hidden" name="tab" value="history">
                <label for="my-from-date">Từ ngày<input id="my-from-date" type="date" name="from_date" value="<?= $h($fromDate) ?>"></label>
                <label for="my-to-date">Đến ngày<input id="my-to-date" type="date" name="to_date" value="<?= $h($toDate) ?>"></label>
                <noscript><button class="button button--primary button--small" type="submit">Lọc</button></noscript>
                <a class="button button--secondary button--small" href="/?action=my&amp;tab=history">Xóa lọc</a>
            </form>
            </details>
            <?php if ($errors !== []): ?><div class="my-validation-errors" role="alert"><?php foreach ($errors as $message): ?><p><?= $h($message) ?></p><?php endforeach; ?></div><?php endif; ?>
            <div class="table-scroll"><table class="employee-table data-table my-history-table">
                <caption class="visually-hidden">Lịch sử chấm công cá nhân</caption>
                <thead><tr><th>Ngày</th><th>Ca</th><th>Giờ vào</th><th>Ảnh vào</th><th>Giờ ra</th><th>Ảnh ra</th><th>Trạng thái vào</th><th>Trạng thái ra</th></tr></thead>
                <tbody><?php if ($attendanceRows === []): ?><tr><td colspan="8"><div class="empty-state">Chưa có lịch sử chấm công phù hợp.</div></td></tr><?php else: foreach ($attendanceRows as $row): ?>
                    <tr>
                        <td data-label="Ngày"><?= $h($row['Ngay'] ?? ($row['GioVao'] ? (new DateTimeImmutable((string)$row['GioVao']))->format('Y-m-d') : '--')) ?></td>
                        <td data-label="Ca làm việc"><?= $h($row['TenCa'] ?? '--') ?><?php if (!empty($row['Timeline'])): ?><div class="work-session-timeline"><?php foreach ($row['Timeline'] as $item): ?><span class="<?= ($item['type'] ?? '') === 'TANG_CA' ? 'is-overtime' : ((($item['type'] ?? '') === 'BREAK') ? 'is-break' : '') ?>"><?= $h($item['name'] ?: 'Ca') ?> · <?= $h($item['start']->format('H:i')) ?>–<?= $h($item['end']->format('H:i')) ?></span><?php endforeach; ?></div><?php endif; ?></td>
                        <td data-label="Giờ vào"><?= $row['GioVao'] ? $h((new DateTimeImmutable((string)$row['GioVao']))->format('H:i:s')) : '--' ?></td>
                        <td class="evidence-cell" data-label="Ảnh vào"><?php
                            $evidenceAttendanceId = (int)($row['MaCC'] ?? 0); $evidenceExtra = ($row['EvidenceSource'] ?? '') === 'session' ? '&source=session' : ''; $evidenceAction = '/?action=my_attendance_image_in'; $evidenceKind = 'Ảnh vào';
                            $evidencePerson = (string)($profile['HoTen'] ?? ''); $evidenceCode = $myEmployeeCode;
                            $evidenceTime = !empty($row['GioVao']) ? (new DateTimeImmutable((string)$row['GioVao']))->format('d/m/Y H:i:s') : '';
                            if ((int)$row['HasImageIn'] === 1) require __DIR__ . '/../partials/evidence_thumbnail.php'; else echo '<span class="evidence-empty">--</span>';
                        ?></td>
                        <td data-label="Giờ ra"><?= $row['GioRa'] ? $h((new DateTimeImmutable((string)$row['GioRa']))->format('H:i:s')) : '--' ?></td>
                        <td class="evidence-cell" data-label="Ảnh ra"><?php
                            $evidenceAction = '/?action=my_attendance_image_out'; $evidenceKind = 'Ảnh ra';
                            $evidenceTime = !empty($row['GioRa']) ? (new DateTimeImmutable((string)$row['GioRa']))->format('d/m/Y H:i:s') : '';
                            if ((int)$row['HasImageOut'] === 1) require __DIR__ . '/../partials/evidence_thumbnail.php'; else echo '<span class="evidence-empty">--</span>';
                        ?></td>
                        <td data-label="Trạng thái vào"><?= $h($row['Statuses']['entry']) ?></td><td data-label="Trạng thái ra"><?= $h($row['Statuses']['exit']) ?></td>
                    </tr>
                <?php endforeach; endif; ?></tbody>
            </table></div>
            <?php if ($totalPages > 1): ?><nav class="attendance-pagination" aria-label="Phân trang lịch sử cá nhân"><?php if ($page > 1): ?><a class="button button--secondary button--small" href="<?= $h($pageUrl($page - 1)) ?>">‹ Trước</a><?php endif; ?><span><?= (int)$page ?> / <?= (int)$totalPages ?></span><?php if ($page < $totalPages): ?><a class="button button--secondary button--small" href="<?= $h($pageUrl($page + 1)) ?>">Sau ›</a><?php endif; ?></nav><?php endif; ?>
        <?php else: ?>
            <h2 class="health-section-title">Thống kê trạng thái</h2>
            <form class="workspace-filters" method="get" data-auto-filter action="/">
                <input type="hidden" name="action" value="my"><input type="hidden" name="tab" value="monitoring">
                <div class="filter-grid">
                    <div class="form-field"><label for="health-from">Từ ngày</label><input id="health-from" type="date" name="from_date" value="<?= $h($fromDate) ?>"><?php if (isset($errors['from_date'])): ?><p class="field-error"><?= $h($errors['from_date']) ?></p><?php endif; ?></div>
                    <div class="form-field"><label for="health-to">Đến ngày</label><input id="health-to" type="date" name="to_date" value="<?= $h($toDate) ?>"><?php if (isset($errors['to_date'])): ?><p class="field-error"><?= $h($errors['to_date']) ?></p><?php endif; ?></div>
                    <div class="monitoring-filter-reset"><noscript><button type="submit" class="button button--primary button--small">Lọc</button></noscript><a class="button button--secondary button--small" href="/?action=my&amp;tab=monitoring">Xóa lọc</a></div>
                </div>
                <?php if (isset($errors['date_range'])): ?><p class="field-error" role="alert"><?= $h($errors['date_range']) ?></p><?php endif; ?>
                <div class="workspace-filter-actions monitoring-page-size-row">
                    <?php foreach ($healthPresets as $days => [$start, $end]):
                        $presetSelected = $fromDate === $start && $toDate === $end;
                        $presetQuery = ['action' => 'my', 'tab' => 'monitoring', 'from_date' => $start, 'to_date' => $end];
                    ?>
                        <a class="button <?= $presetSelected ? 'button--primary' : 'button--secondary' ?> button--small" href="<?= $h('/?' . http_build_query($presetQuery)) ?>" <?= $presetSelected ? 'aria-current="true"' : '' ?>><?= (int)$days ?> ngày</a>
                    <?php endforeach; ?>
                </div>
            </form>
            <?php if ($error === null && $errors === []): ?>
                <?php require __DIR__ . '/../health/status_statistics.php'; ?>
            <?php endif; ?>
            <h2 class="health-section-title">Lịch sử sức khỏe (tối đa 30 bản ghi mới nhất)</h2>
            <div class="my-history-block">
                <div class="table-scroll"><table class="employee-table data-table">
                    <caption class="visually-hidden">Lịch sử sức khỏe cá nhân</caption>
                    <thead><tr><th>Nhịp tim</th><th>SpO₂</th><th>Trạng thái</th><th>Thời gian</th></tr></thead>
                    <tbody><?php if ($healthRows === []): ?><tr><td colspan="4"><div class="empty-state">Chưa có dữ liệu sức khỏe.</div></td></tr><?php else: foreach ($healthRows as $row):
                        $healthStatusLabel = match ((int)($row['MaBieuHien'] ?? 0)) {
                            1 => 'Bình thường',
                            2 => 'Mệt mỏi',
                            default => 'Chưa có kết quả',
                        };
                    ?><tr><td data-label="Nhịp tim"><?= $row['NhipTim'] === null ? '--' : $h($row['NhipTim']) . ' bpm' ?></td><td data-label="SpO₂"><?= $row['SpO2'] === null ? '--' : $h($row['SpO2']) . '%' ?></td><td data-label="Trạng thái"><?= $h($healthStatusLabel) ?></td><td data-label="Thời gian"><?= $h($row['ThoiGian']) ?></td></tr><?php endforeach; endif; ?></tbody>
                </table></div>
            </div>
        <?php endif; ?>
    </section>
</main>
<?php require __DIR__ . '/../partials/evidence_lightbox.php'; ?>
<script src="/public/js/evidence_lightbox.js" defer></script>
<?php require __DIR__ . '/../layouts/footer.php'; ?>

