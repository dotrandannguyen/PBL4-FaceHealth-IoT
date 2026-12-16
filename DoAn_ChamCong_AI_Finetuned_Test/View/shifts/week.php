<?php
$weekDays = array_map(static fn(int $i): DateTimeImmutable => $weekStart->modify("+$i days"), range(0, 6));
$dayLabels = ['T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'CN'];
$byEmployeeDay = [];
foreach (($weekAssignments ?? []) as $entry) {
    $byEmployeeDay[(int)$entry['MaNV']][(string)$entry['NgayLamViec']][] = $entry;
}
?>
<section class="workspace-section shift-week-board" aria-label="Lịch phân ca theo tuần">
    <?php if ($employees === []): ?>
        <p class="empty-state">Chưa có nhân viên để phân ca.</p>
    <?php else: ?>
    <div class="shift-week-scroll" tabindex="0" role="region" aria-label="Bảng lịch tuần">
        <table class="shift-week-table">
            <caption class="visually-hidden">Lịch phân ca từ <?= $weekStart->format('d/m/Y') ?> đến <?= $weekLast->format('d/m/Y') ?></caption>
            <thead><tr>
                <th scope="col">Nhân viên</th>
                <?php foreach ($weekDays as $i => $day): ?>
                    <th scope="col" class="<?= $day->format('Y-m-d') === $selectedDate ? 'is-selected-day' : '' ?>"><?= $dayLabels[$i] ?><span><?= $day->format('d/m') ?></span>
                        <?php if (isset($weekExceptions['holidays'][$day->format('Y-m-d')])): ?>
                            <small title="<?= htmlspecialchars($weekExceptions['holidays'][$day->format('Y-m-d')], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>">Nghỉ chung</small>
                        <?php endif; ?>
                    </th>
                <?php endforeach; ?>
            </tr></thead>
            <tbody>
            <?php foreach ($employees as $person):
                $employeeId = (int)$person['MaNV'];
                $employeeName = htmlspecialchars((string)$person['HoTen'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'); ?>
                <tr>
                    <th scope="row"><strong><?= $employeeName ?></strong><small>NV<?= str_pad((string)$employeeId, 3, '0', STR_PAD_LEFT) ?></small></th>
                    <?php foreach ($weekDays as $day):
                        $key = $day->format('Y-m-d');
                        $entries = $byEmployeeDay[$employeeId][$key] ?? []; ?>
                        <td class="<?= $key === $selectedDate ? 'is-selected-day' : '' ?>">
                            <?php foreach ($entries as $entry): ?>
                                <a class="shift-week-card<?= ($entry['LoaiCa'] ?? '') === 'TANG_CA' ? ' is-overtime' : '' ?>" href="<?= $scheduleUrl($key, ['edit_assignment' => (int)$entry['MaPhanCa']]) ?>#shift-editor">
                                    <strong><?= htmlspecialchars((string)$entry['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></strong>
                                    <span><?= htmlspecialchars(substr((string)$entry['GioBatDau'], 0, 5), ENT_QUOTES, 'UTF-8') ?>–<?= htmlspecialchars(substr((string)$entry['GioKetThuc'], 0, 5), ENT_QUOTES, 'UTF-8') ?></span>
                                </a>
                            <?php endforeach; ?>
                            <?php if (isset($weekExceptions['leave'][$employeeId][$key])): ?>
                                <span class="shift-week-add">Nghỉ phép</span>
                            <?php else: ?>
                            <a class="shift-week-add<?= $entries !== [] ? ' has-shifts' : '' ?>" href="<?= $scheduleUrl($key, ['employee' => $employeeId]) ?>#shift-editor"
                               data-shift-add data-employee-id="<?= $employeeId ?>" data-employee-name="<?= $employeeName ?>" data-work-date="<?= $key ?>" data-work-label="<?= $day->format('d/m/Y') ?>"
                               aria-label="Phân ca cho <?= $employeeName ?> ngày <?= $day->format('d/m/Y') ?>"><?= $entries === [] ? '+ Phân ca' : '+ Thêm ca' ?></a>
                            <?php endif; ?>
                        </td>
                    <?php endforeach; ?>
                </tr>
            <?php endforeach; ?>
            </tbody>
        </table>
    </div>
    <?php endif; ?>
</section>
