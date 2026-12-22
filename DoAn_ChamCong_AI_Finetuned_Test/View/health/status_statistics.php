<?php
/** Read-only summary for the authenticated employee. */
$formatStatusRate = static function (int $count, ?float $percent): string {
    return $percent === null ? '—' : $count . ' (' . number_format($percent, 1, ',', '.') . '%)';
};
?>
<section class="health-statistics" aria-label="Thống kê trạng thái cá nhân">
    <div class="table-scroll"><table class="employee-table data-table">
        <caption class="visually-hidden">Tỷ lệ kết quả nhận biết dấu hiệu mệt mỏi</caption>
        <thead><tr>
            <th>Số ngày có kết quả</th><th>Tổng lượt có kết quả</th><th>Bình thường (lượt / %)</th><th>Mệt mỏi (lượt / %)</th>
        </tr></thead>
        <tbody><tr>
            <td data-label="Số ngày có kết quả"><?= (int)$healthStatistics['RecordedDays'] ?></td>
            <td data-label="Tổng lượt có kết quả"><?= (int)$healthStatistics['TotalCount'] ?></td>
            <td data-label="Bình thường"><?= $h($formatStatusRate($healthStatistics['NormalCount'], $healthStatistics['NormalPercent'])) ?></td>
            <td data-label="Mệt mỏi"><?= $h($formatStatusRate($healthStatistics['FatigueCount'], $healthStatistics['FatiguePercent'])) ?></td>
        </tr></tbody>
    </table></div>
    <p class="health-statistics-note">Tỷ lệ tính trên các lượt có kết quả Bình thường hoặc Mệt mỏi trong khoảng ngày đã chọn. Dấu — nghĩa là chưa có kết quả. Kết quả chỉ dùng để tham khảo.</p>
</section>
