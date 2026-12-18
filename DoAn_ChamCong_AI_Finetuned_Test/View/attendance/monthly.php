<?php require __DIR__ . '/../layouts/header.php'; ?>
<?php
$h = static fn(mixed $value): string => htmlspecialchars((string)$value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
$csvUrl = '/?' . http_build_query(['action' => 'monthly_attendance', 'month' => $month, 'employee_id' => $selectedId ?? '', 'format' => 'csv']);
?>
<main class="page-container">
    <section class="workspace" aria-labelledby="monthly-attendance-heading">
        <h1 class="visually-hidden" id="monthly-attendance-heading">Tổng hợp công tháng</h1>
        <form class="workspace-filters monthly-attendance-filters" method="get" data-auto-filter action="/">
            <input type="hidden" name="action" value="monthly_attendance">
            <label for="admin-work-month">Tháng/Năm
                <input type="month" id="admin-work-month" name="month" value="<?= $h($month) ?>" required>
            </label>
            <label for="admin-work-employee">Nhân viên
                <select id="admin-work-employee" name="employee_id">
                    <option value="">Tất cả nhân viên</option>
                    <?php foreach ($employees as $employee): $id = (int)$employee['MaNV']; ?>
                        <option value="<?= $id ?>"<?= $id === $selectedId ? ' selected' : '' ?>><?= $h($employee['HoTen']) ?></option>
                    <?php endforeach; ?>
                </select>
            </label>
            <noscript><button class="button button--primary button--small" type="submit">Xem tổng hợp</button></noscript>
            <?php if ($errors === [] && $report !== []): ?><a class="button button--secondary button--small" href="<?= $h($csvUrl) ?>">Xuất CSV</a><?php endif; ?>
        </form>
        <?php if ($errors !== []): ?>
            <div class="notice notice--error" role="alert"><?php foreach ($errors as $message): ?><p><?= $h($message) ?></p><?php endforeach; ?></div>
        <?php else: ?>
            <div class="table-scroll">
                <table class="employee-table data-table">
                    <caption class="visually-hidden">Chấm công theo từng nhân viên trong tháng <?= $h($month) ?></caption>
                    <thead><tr>
                        <th scope="col">Mã nhân viên</th><th scope="col">Nhân viên</th><th scope="col">Ngày có đủ lượt</th><th scope="col">Giờ làm</th><th scope="col">Tăng ca</th><th scope="col">Đi trễ</th><th scope="col">Về sớm</th><th scope="col">Nghỉ chung (ngày)</th><th scope="col">Nghỉ phép (ngày)</th><th scope="col">Vắng ca</th>
                    </tr></thead>
                    <tbody>
                    <?php if ($report === []): ?>
                        <tr><td colspan="10"><div class="empty-state">Không có nhân viên phù hợp.</div></td></tr>
                    <?php else: foreach ($report as $row): $t = $row['totals']; ?>
                        <tr>
                            <td data-label="Mã nhân viên"><?= $h($row['code']) ?></td>
                            <td data-label="Nhân viên"><?= $h($row['name']) ?></td>
                            <td data-label="Ngày có đủ lượt"><?= (int)$t['work_days'] ?></td>
                            <td data-label="Giờ làm"><?= $h(MonthlyAttendanceSummary::formatDuration($t['worked_seconds'])) ?></td>
                            <td data-label="Tăng ca"><?= $h(MonthlyAttendanceSummary::formatDuration($t['overtime_seconds'])) ?></td>
                            <td data-label="Đi trễ"><?= (int)$t['late'] ?></td>
                            <td data-label="Về sớm"><?= (int)$t['early'] ?></td>
                            <td data-label="Nghỉ chung (ngày)"><?= (int)$t['holidays'] ?></td>
                            <td data-label="Nghỉ phép (ngày)"><?= (int)$t['leave_days'] ?></td>
                            <td data-label="Vắng ca"><?= (int)$t['absent'] ?></td>
                        </tr>
                    <?php endforeach; endif; ?>
                    </tbody>
                </table>
            </div>
        <?php endif; ?>
    </section>
</main>
<?php require __DIR__ . '/../layouts/footer.php'; ?>
