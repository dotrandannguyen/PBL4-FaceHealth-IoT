<?php
/** Admin summary, restricted by the authenticated MonitoringController. */
$formatStatusRate = static function (int $count, ?float $percent): string {
    return $percent === null ? '—' : $count . ' (' . number_format($percent, 1, ',', '.') . '%)';
};
?>
<section class="health-statistics" aria-labelledby="admin-health-statistics-title">
    <h2 class="health-section-title" id="admin-health-statistics-title">Thống kê trạng thái theo nhân viên</h2>
    <?php if ($healthStatistics === []): ?>
        <div class="empty-state workspace-empty">Không có nhân viên phù hợp.</div>
    <?php else: ?>
        <div class="table-scroll"><table class="employee-table data-table">
            <caption class="visually-hidden">Tỷ lệ kết quả nhận biết dấu hiệu mệt mỏi</caption>
            <thead><tr><th>Mã NV</th><th>Họ tên</th><th>Số ngày có kết quả</th><th>Tổng lượt có kết quả</th><th>Bình thường (lượt / %)</th><th>Mệt mỏi (lượt / %)</th></tr></thead>
            <tbody><?php foreach ($healthStatistics as $stat): ?>
                <tr>
                    <td data-label="Mã nhân viên"><span class="employee-code">NV<?= str_pad((string)(int)$stat['MaNV'], 3, '0', STR_PAD_LEFT) ?></span></td>
                    <td data-label="Họ tên"><?= $h($stat['HoTen']) ?></td>
                    <td data-label="Số ngày có kết quả"><?= (int)$stat['RecordedDays'] ?></td>
                    <td data-label="Tổng lượt có kết quả"><?= (int)$stat['TotalCount'] ?></td>
                    <td data-label="Bình thường"><?= $h($formatStatusRate($stat['NormalCount'], $stat['NormalPercent'])) ?></td>
                    <td data-label="Mệt mỏi"><?= $h($formatStatusRate($stat['FatigueCount'], $stat['FatiguePercent'])) ?></td>
                </tr>
            <?php endforeach; ?></tbody>
        </table></div>
        <p class="health-statistics-note">Tỷ lệ tính trên các lượt có kết quả Bình thường hoặc Mệt mỏi trong khoảng ngày đã chọn. Dấu — nghĩa là chưa có kết quả. Kết quả chỉ dùng để tham khảo.</p>
    <?php endif; ?>
</section>
