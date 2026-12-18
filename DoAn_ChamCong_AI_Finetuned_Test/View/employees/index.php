<?php
$listedEmployees = array_merge($employees, $inactiveEmployees ?? []);
require __DIR__ . '/../layouts/header.php';
?>
<main class="page-container">
    <section class="workspace" id="face-enrollment" aria-labelledby="employee-list-title">
        <?php if ($successMessage !== null): ?>
            <div class="notice notice--success" role="status"><?= htmlspecialchars((string)$successMessage, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></div>
        <?php endif; ?>
        <?php if ($deleteWarningMessage !== null): ?>
            <div class="notice notice--warning" role="alert"><?= htmlspecialchars((string)$deleteWarningMessage, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></div>
        <?php endif; ?>
        <?php if ($deleteErrorMessage !== null): ?>
            <div class="notice notice--error" role="alert"><?= htmlspecialchars((string)$deleteErrorMessage, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></div>
        <?php endif; ?>
        <div class="workspace-toolbar">
            <h1 class="visually-hidden" id="employee-list-title">Danh sách nhân viên</h1>
            <div class="employee-search-actions">
                <label class="search-field">
                    <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
                        <circle cx="10.8" cy="10.8" r="6.3" stroke="currentColor" stroke-width="1.7"/>
                        <path d="m15.5 15.5 4 4" stroke="currentColor" stroke-width="1.7" stroke-linecap="round"/>
                    </svg>
                    <span class="visually-hidden">Tìm theo mã nhân viên hoặc họ tên</span>
                    <input id="employee-search" type="search" placeholder="Tìm mã nhân viên hoặc họ tên" autocomplete="off">
                </label>
                <a class="button button--primary" href="/?action=create">Thêm nhân viên</a>
            </div>
        </div>
        <div class="employee-list-controls" aria-label="Lọc danh sách nhân viên">
            <label for="employee-status-filter">Trạng thái</label>
            <select id="employee-status-filter"><option value="active">Đang làm việc</option><option value="inactive">Đã nghỉ việc</option><option value="all">Tất cả</option></select>
            <label for="employee-page-size">Số dòng mỗi trang</label>
            <select id="employee-page-size"><option value="10">10</option><option value="25">25</option><option value="50">50</option></select>
        </div>

        <?php if ($error !== null): ?>
            <div class="notice notice--error" role="alert"><?= htmlspecialchars($error, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></div>
        <?php elseif ($listedEmployees === []): ?>
            <div class="empty-state">Chưa có nhân viên trong hệ thống.</div>
        <?php else: ?>
            <div class="table-scroll">
                <table class="employee-table employees-list-table">
                    <caption class="visually-hidden">Danh sách nhân viên và trạng thái đăng ký khuôn mặt</caption>
                    <thead>
                    <tr>
                        <th scope="col">Nhân viên <span aria-live="polite">(<span id="visible-count"><?= count($employees) ?></span>)</span></th>
                        <th scope="col">Khuôn mặt</th>
                        <th scope="col"><span class="visually-hidden">Thao tác</span></th>
                    </tr>
                    </thead>
                    <tbody id="employee-rows">
                    <?php foreach ($listedEmployees as $employee): ?>
                        <?php
                        $employeeId = (int)$employee['MaNV'];
                        $employeeCode = 'NV' . str_pad((string)$employeeId, 3, '0', STR_PAD_LEFT);
                        $employeeName = (string)($employee['HoTen'] ?? '');
                        $employeeUsername = (string)($employee['TenDangNhap'] ?? '');
                        $faceCount = (int)($employee['FaceEmbeddingCount'] ?? 0);
                        $isInactive = (int)($employee['DaXoa'] ?? 0) === 1;
                        $searchValue = $employeeCode . ' ' . $employeeId . ' ' . $employeeName . ' ' . $employeeUsername;
                        $deleteConfirmation = 'Bạn có chắc muốn xóa nhân viên ' . $employeeCode . ' – '
                            . ($employeeName !== '' ? $employeeName : 'Chưa cập nhật')
                            . '? Chỉ có thể xóa nếu nhân viên chưa đăng ký khuôn mặt và không có lịch sử hoặc dữ liệu liên quan. Nếu đủ điều kiện, hồ sơ và tài khoản liên kết sẽ bị xóa vĩnh viễn; thao tác này không thể hoàn tác.';
                        ?>
                        <tr class="employee-row" data-status="<?= $isInactive ? 'inactive' : 'active' ?>" data-search="<?= htmlspecialchars($searchValue, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>">
                                                        <?php $nameParts = preg_split('/\s+/u', trim($employeeName)) ?: []; $nameInitial = $employeeName === '' ? '?' : mb_strtoupper(mb_substr((string)end($nameParts), 0, 1, 'UTF-8'), 'UTF-8'); ?>
                            <td class="employee-name" data-label="Nhân viên"><span class="person-cell"><span class="person-avatar" aria-hidden="true"><?= htmlspecialchars($nameInitial, ENT_QUOTES, 'UTF-8') ?></span><span><?= htmlspecialchars($employeeName !== '' ? $employeeName : 'Chưa cập nhật', ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?><small class="person-sub"><?= htmlspecialchars($employeeCode, ENT_QUOTES, 'UTF-8') ?><?= $isInactive ? ' · Đã nghỉ việc' : '' ?></small></span></span></td>
                            <td data-label="Khuôn mặt">
                                <?php if ($faceCount >= 5): ?>
                                    <span class="status-text status-text--success">Đã đăng ký</span>
                                <?php else: ?>
                                    <span class="status-text status-text--warning">Chưa đăng ký</span>
                                <?php endif; ?>
                            </td>
                            <td class="employee-actions" data-label="Thao tác">
                                <details class="employee-action-menu">
                                    <summary class="employee-action-trigger"><span>Thao tác</span><span class="employee-action-dots" aria-hidden="true">···</span></summary>
                                    <div class="employee-action-list" role="group" aria-label="Thao tác với <?= htmlspecialchars($employeeCode, ENT_QUOTES, 'UTF-8') ?>">
                                        <?php if ($isInactive): ?>
                                        <form class="employee-action-form" method="post" action="/?action=restore_employee">
                                            <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>">
                                            <input type="hidden" name="MaNV" value="<?= $employeeId ?>">
                                            <button class="employee-action-item" type="submit">Khôi phục</button>
                                        </form>
                                        <?php else: ?>
                                        <a class="employee-action-item" href="/?action=edit&amp;id=<?= $employeeId ?>">Sửa thông tin</a>
                                        <a class="employee-action-item" href="/?action=edit&amp;id=<?= $employeeId ?>#face-management"><?= $faceCount >= 5 ? 'Cập nhật khuôn mặt' : 'Đăng ký khuôn mặt' ?></a>
                                        <form class="employee-action-form" method="post" action="/?action=soft_delete_employee" onsubmit="return confirm('Chuyển nhân viên này sang trạng thái nghỉ việc? Lịch sử và mẫu khuôn mặt sẽ được giữ nguyên.')">
                                            <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>">
                                            <input type="hidden" name="MaNV" value="<?= $employeeId ?>">
                                            <button class="employee-action-item" type="submit">Nghỉ việc</button>
                                        </form>
                                        <form class="employee-action-form" method="post" action="/?action=delete_employee" onsubmit="return confirm(this.dataset.confirm)" data-confirm="<?= htmlspecialchars($deleteConfirmation, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>">
                                            <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>">
                                            <input type="hidden" name="MaNV" value="<?= $employeeId ?>">
                                            <button class="employee-action-item employee-action-item--danger" type="submit">Xóa vĩnh viễn</button>
                                        </form>
                                        <?php endif; ?>
                                    </div>
                                </details>
                            </td>
                        </tr>
                    <?php endforeach; ?>
                    </tbody>
                </table>
            </div>
            <p class="empty-search" id="empty-search" hidden>Không tìm thấy nhân viên phù hợp.</p>
            <nav class="employee-pagination" id="employee-pagination" aria-label="Phân trang nhân viên">
                <button class="button button--secondary button--small" type="button" id="employee-page-prev">Trang trước</button>
                <span id="employee-page-summary" aria-live="polite"></span>
                <button class="button button--secondary button--small" type="button" id="employee-page-next">Trang sau</button>
            </nav>
        <?php endif; ?>
    </section>
</main>
<?php require __DIR__ . '/../layouts/footer.php'; ?>

