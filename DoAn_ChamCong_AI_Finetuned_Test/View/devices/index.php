<?php require __DIR__ . '/../layouts/header.php'; ?>
<?php $h = static fn(mixed $value): string => htmlspecialchars((string)($value ?? ''), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8'); ?>
<main class="page-container">
    <section class="workspace" aria-labelledby="device-list-title">
        <div class="workspace-toolbar">
            <h1 id="device-list-title">Thiết bị<?php if ($error === null): ?> (<?= count($devices) ?>)<?php endif; ?></h1>
        </div>

        <?php if ($error !== null): ?>
            <div class="notice notice--error" role="alert"><?= $h($error) ?></div>
        <?php elseif ($devices === []): ?>
            <div class="empty-state">Chưa có thiết bị được khai báo.</div>
        <?php else: ?>
            <div class="table-scroll">
                <table class="employee-table data-table">
                    <caption class="visually-hidden">Danh sách thiết bị chấm công</caption>
                    <thead>
                        <tr><th scope="col">Mã thiết bị</th><th scope="col">Loại thiết bị</th><th scope="col">Trạng thái</th><th scope="col">Màn hình chấm công</th></tr>
                    </thead>
                    <tbody>
                        <?php foreach ($devices as $device): ?>
                            <tr>
                                <td data-label="Mã thiết bị"><span class="employee-code">TB<?= str_pad((string)(int)$device['MaTB'], 3, '0', STR_PAD_LEFT) ?></span></td>
                                <td data-label="Loại thiết bị"><?= $h($device['LoaiTB'] ?? '--') ?></td>
                                <td data-label="Trạng thái"><?= $h($device['TrangThai'] ?? '--') ?></td>
                                <td data-label="Màn hình chấm công">
                                    <?php if ($attendanceCameraDeviceId !== null && (int)$device['MaTB'] === $attendanceCameraDeviceId): ?>
                                        <a class="button button--secondary button--small" href="/?action=man-hinh-cham-cong&amp;device_id=<?= (int)$device['MaTB'] ?>">Mở màn hình chấm công</a>
                                    <?php else: ?>
                                        <span class="employee-meta">Chưa gán camera</span>
                                    <?php endif; ?>
                                </td>
                            </tr>
                        <?php endforeach; ?>
                    </tbody>
                </table>
            </div>
        <?php endif; ?>
    </section>
</main>
<?php require __DIR__ . '/../layouts/footer.php'; ?>

