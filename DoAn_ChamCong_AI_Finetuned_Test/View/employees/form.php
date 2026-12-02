<?php
require __DIR__ . '/../layouts/header.php';
$isEdit = $mode === 'edit';
$employeeId = $isEdit ? (int)$employee['MaNV'] : null;
$employeeName = $values['HoTen'] ?? ($employee['HoTen'] ?? '');
$employeeUsername = $values['TenDangNhap'] ?? ($employee['TenDangNhap'] ?? '');
$employeeHasAccount = (bool)($employee['HasAccount'] ?? false);
$formAction = $isEdit ? '/?action=update&amp;id=' . $employeeId : '/?action=store';
$h = static fn(mixed $value): string => htmlspecialchars((string)($value ?? ''), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
?>
<main class="page-container page-container--form">
    <div class="form-page-heading"><a class="back-link" href="/">&larr; Nhân viên</a><h1><?= $isEdit ? 'Sửa NV' . str_pad((string)$employeeId, 3, '0', STR_PAD_LEFT) : 'Thêm nhân viên' ?></h1></div>

    <section class="workspace employee-form-workspace" aria-label="Thông tin nhân viên">
    <?php if ($errors !== []): ?>
        <div class="notice notice--error" role="alert">Vui lòng kiểm tra lại thông tin được đánh dấu bên dưới.</div>
    <?php endif; ?>

    <form class="employee-form" method="post" action="<?= $formAction ?>">
        <input type="hidden" name="_csrf_token" value="<?= $h($csrfToken) ?>">

        <section class="employee-form-section" aria-labelledby="employee-details-title">
            <div class="employee-form-section-heading">
                <h2 id="employee-details-title">Thông tin nhân viên</h2>
            </div>
            <div class="employee-form-grid">
                <?php if ($isEdit): ?>
                    <div class="form-field">
                        <label for="employee-code">Mã nhân viên</label>
                        <input id="employee-code" type="text" value="NV<?= $h(str_pad((string)$employeeId, 3, '0', STR_PAD_LEFT)) ?>" readonly>
                    </div>
                <?php endif; ?>

                <div class="form-field">
                    <label for="employee-name">Họ tên <span aria-hidden="true">*</span></label>
                    <input
                        id="employee-name"
                        name="HoTen"
                        type="text"
                        value="<?= $h($employeeName) ?>"
                        maxlength="100"
                        autocomplete="name"
                        required
                        aria-invalid="<?= isset($errors['HoTen']) ? 'true' : 'false' ?>"
                        <?= isset($errors['HoTen']) ? 'aria-describedby="employee-name-error"' : '' ?>
                    >
                    <?php if (isset($errors['HoTen'])): ?><p class="field-error" id="employee-name-error"><?= $h($errors['HoTen']) ?></p><?php endif; ?>
                </div>

                <div class="form-field">
                    <label for="employee-username">Tên đăng nhập<?= (!$isEdit || $employeeHasAccount) ? ' *' : '' ?></label>
                    <input
                        id="employee-username"
                        name="TenDangNhap"
                        type="text"
                        value="<?= $h($employeeUsername) ?>"
                        maxlength="50"
                        autocomplete="username"
                        <?= (!$isEdit || $employeeHasAccount) ? 'required' : '' ?>
                        aria-invalid="<?= isset($errors['TenDangNhap']) ? 'true' : 'false' ?>"
                        <?= isset($errors['TenDangNhap']) ? 'aria-describedby="employee-username-error"' : '' ?>
                    >
                    <?php if (isset($errors['TenDangNhap'])): ?><p class="field-error" id="employee-username-error"><?= $h($errors['TenDangNhap']) ?></p><?php endif; ?>
                    <?php if ($isEdit && !$employeeHasAccount): ?><small>Để trống nếu chưa tạo tài khoản đăng nhập cho nhân viên này.</small><?php endif; ?>
                </div>

                <div class="form-field">
                    <label for="employee-password"><?= $employeeHasAccount ? 'Mật khẩu mới' : 'Mật khẩu' ?><?= (!$isEdit || (!$employeeHasAccount && $employeeUsername !== '')) ? ' *' : '' ?></label>
                    <input
                        id="employee-password"
                        name="MatKhau"
                        type="password"
                        minlength="8"
                        autocomplete="new-password"
                        <?= (!$isEdit || (!$employeeHasAccount && $employeeUsername !== '')) ? 'required' : '' ?>
                        aria-invalid="<?= isset($errors['MatKhau']) ? 'true' : 'false' ?>"
                        <?= isset($errors['MatKhau']) ? 'aria-describedby="employee-password-error"' : '' ?>
                    >
                    <?php if (isset($errors['MatKhau'])): ?><p class="field-error" id="employee-password-error"><?= $h($errors['MatKhau']) ?></p><?php endif; ?>
                    <?php if ($employeeHasAccount): ?><small>Để trống để giữ mật khẩu hiện tại.</small><?php endif; ?>
                </div>

                <div class="form-field" data-password-confirmation data-required="true" data-has-error="<?= isset($errors['XacNhanMatKhau']) ? 'true' : 'false' ?>" <?= isset($errors['XacNhanMatKhau']) ? '' : 'hidden' ?>>
                    <label for="employee-password-confirm">Xác nhận mật khẩu mới <span data-password-confirm-indicator aria-hidden="true" hidden>*</span></label>
                    <input
                        id="employee-password-confirm"
                        name="XacNhanMatKhau"
                        type="password"
                        minlength="8"
                        autocomplete="new-password"
                        <?= isset($errors['XacNhanMatKhau']) ? 'required' : '' ?>
                        aria-invalid="<?= isset($errors['XacNhanMatKhau']) ? 'true' : 'false' ?>"
                        <?= isset($errors['XacNhanMatKhau']) ? 'aria-describedby="employee-password-confirm-error"' : '' ?>
                    >
                    <?php if (isset($errors['XacNhanMatKhau'])): ?><p class="field-error" id="employee-password-confirm-error"><?= $h($errors['XacNhanMatKhau']) ?></p><?php endif; ?>
                </div>

            </div>
        </section>

        <div class="form-actions">
            <a class="button button--secondary" href="/">Hủy</a>
            <button class="button button--primary" type="submit"><?= $isEdit ? 'Lưu thay đổi' : 'Tạo nhân viên' ?></button>
        </div>
    </form>

    <?php if ($isEdit): ?>
        <?php
        $faceCount = count($faceSamples);
        $faceRegistered = $faceCount >= 5;
        ?>
        <section class="face-management" id="face-management" aria-labelledby="face-management-title">
            <div class="face-management-heading">
                <div class="face-status-copy">
                    <div class="face-status-title-row">
                        <h2 id="face-management-title">Đăng ký khuôn mặt</h2>
                        <span class="status-pill <?= $faceRegistered ? 'status-pill--success' : 'status-pill--neutral' ?>">
                            <?= $faceRegistered ? 'Đã đăng ký' : 'Chưa đăng ký' ?>
                        </span>
                    </div>
                </div>
                <div class="face-management-actions">
                    <button class="button button--primary" type="button" data-face-start <?= $attendanceCameraDeviceId === null ? 'disabled title="Camera chưa được cấu hình. Vui lòng liên hệ quản trị viên."' : '' ?>>
                        <?= $faceRegistered ? 'Cập nhật khuôn mặt' : 'Đăng ký khuôn mặt' ?>
                    </button>
                    <?php if ($faceCount > 0): ?>
                        <button class="button button--secondary button--danger-text" type="button" data-face-delete>Xóa đăng ký</button>
                    <?php endif; ?>
                </div>
            </div>
            <?php if ($faceSamples === []): ?>
                <p class="empty-state face-empty-state">Chưa có dữ liệu khuôn mặt.</p>
            <?php else: ?>
                <div class="face-sample-grid">
                        <?php foreach ($faceSamples as $sampleIndex => $sample): ?>
                        <?php
                        $embeddingId = (int)$sample['MaEmbedding'];
                        $createdAt = $sample['ThoiGianTao'] !== null
                            ? date('d/m/Y H:i', strtotime((string)$sample['ThoiGianTao']))
                            : 'Không rõ thời gian';
                        ?>
                        <article class="face-sample">
                            <?php if ((int)$sample['HasImage'] === 1): ?>
                                <button class="face-sample-image" type="button" data-face-preview="/?action=face_image&amp;id=<?= $embeddingId ?>" aria-label="Xem ảnh khuôn mặt <?= $sampleIndex + 1 ?>">
                                    <img src="/?action=face_image&amp;id=<?= $embeddingId ?>" alt="Ảnh khuôn mặt <?= $sampleIndex + 1 ?>" loading="lazy">
                                </button>
                                <p class="face-sample-title">Mẫu khuôn mặt</p>
                            <?php else: ?>
                                <div class="face-sample-legacy" aria-hidden="true"><span>Ảnh</span></div>
                                <p class="face-sample-title">Mẫu khuôn mặt cũ</p>
                                <p class="face-sample-note">Không có ảnh xem trước</p>
                            <?php endif; ?>
                            <time class="face-sample-meta" datetime="<?= htmlspecialchars((string)($sample['ThoiGianTao'] ?? ''), ENT_QUOTES, 'UTF-8') ?>"><?= htmlspecialchars($createdAt, ENT_QUOTES, 'UTF-8') ?></time>
                        </article>
                    <?php endforeach; ?>
                </div>
            <?php endif; ?>

<dialog class="face-enrollment-dialog" data-face-enrollment data-employee-id="<?= $employeeId ?>" data-csrf="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>" data-face-count="<?= $faceCount ?>" data-device-id="<?= $attendanceCameraDeviceId === null ? '' : (int)$attendanceCameraDeviceId ?>" aria-labelledby="face-enrollment-title">
                <header class="face-dialog-header">
                    <div>
                        <p class="eyebrow">ĐĂNG KÝ KHUÔN MẶT · NV<?= str_pad((string)$employeeId, 3, '0', STR_PAD_LEFT) ?></p>
                        <h2 id="face-enrollment-title">Thu 5 mẫu khuôn mặt</h2>
                        <p>Camera chỉ hoạt động trong phiên đăng ký này. Hệ thống sẽ hướng dẫn lần lượt 5 hướng.</p>
                    </div>
                    <button class="icon-button" type="button" data-face-dialog-close aria-label="Đóng đăng ký">×</button>
                </header>
                <div class="face-dialog-options">
                    <label class="form-field">
                        <span>Thiết bị camera</span>
                        <select data-face-device <?= $attendanceCameraDeviceId === null ? 'disabled' : '' ?>>
                            <?php if ($attendanceCameraDeviceId === null): ?>
                                <option value="">Chưa chọn camera</option>
                            <?php else: ?>
                                <?php foreach ($attendanceDevices as $attendanceDevice): ?>
                                    <?php if ((int)$attendanceDevice['MaTB'] === $attendanceCameraDeviceId): ?>
                                        <option value="<?= $attendanceCameraDeviceId ?>">TB<?= str_pad((string)$attendanceCameraDeviceId, 3, '0', STR_PAD_LEFT) ?> · <?= htmlspecialchars((string)($attendanceDevice['LoaiTB'] ?? 'Thiết bị'), ENT_QUOTES, 'UTF-8') ?></option>
                                    <?php endif; ?>
                                <?php endforeach; ?>
                            <?php endif; ?>
                        </select>
                    </label>
                    <label class="form-field">
                        <span>Chế độ đăng ký</span>
                        <select data-face-mode>
                            <option value="AUTO">Tự động · 5 hướng</option>
                            <option value="MANUAL">Chụp từng hướng</option>
                        </select>
                    </label>
                </div>
                <div class="face-enrollment">
                    <div class="face-enrollment-camera-wrap">
                        <img class="face-enrollment-camera" data-face-camera alt="Khung hình camera đăng ký khuôn mặt" hidden>
                        <div class="face-enrollment-guide" data-face-guide data-state="adjust" aria-hidden="true"></div>
                        <div class="face-enrollment-camera-empty" data-face-camera-empty><?= $attendanceCameraDeviceId === null ? 'Camera chưa được cấu hình. Vui lòng liên hệ quản trị viên.' : 'Camera sẽ mở khi bắt đầu đăng ký.' ?></div>
                        <button class="button button--secondary face-camera-retry" type="button" data-face-camera-retry hidden>Thử lại kết nối camera</button>
                    </div>
                    <div class="face-enrollment-progress" aria-live="polite">
                        <p class="face-enrollment-step" data-face-step>Bước 1/5 · Chính diện</p>
                        <p class="face-enrollment-feedback" data-face-feedback>Làm theo chỉ dẫn cho từng hướng. Hệ thống sẽ tự chụp khi hình ảnh phù hợp.</p>
                        <ol class="face-pose-list" data-face-pose-list>
                            <li data-pose="frontal">Chính diện</li>
                            <li data-pose="left">Nghiêng trái</li>
                            <li data-pose="right">Nghiêng phải</li>
                            <li data-pose="up">Ngẩng nhẹ</li>
                            <li data-pose="down">Cúi nhẹ</li>
                        </ol>
                    </div>
                    <div class="face-enrollment-thumbnails" data-face-thumbnails aria-label="Ảnh tạm của năm góc">
                        <figure data-pose-thumb="frontal"><img alt="Ảnh tạm chính diện"><figcaption>Chính diện</figcaption></figure>
                        <figure data-pose-thumb="left"><img alt="Ảnh tạm nghiêng trái"><figcaption>Nghiêng trái</figcaption></figure>
                        <figure data-pose-thumb="right"><img alt="Ảnh tạm nghiêng phải"><figcaption>Nghiêng phải</figcaption></figure>
                        <figure data-pose-thumb="up"><img alt="Ảnh tạm ngẩng lên"><figcaption>Ngẩng lên</figcaption></figure>
                        <figure data-pose-thumb="down"><img alt="Ảnh tạm cúi xuống"><figcaption>Cúi xuống</figcaption></figure>
                    </div>
                    <div class="face-enrollment-actions">
                        <button class="button button--secondary" type="button" data-face-cancel hidden>Hủy phiên</button>
                        <button class="button button--secondary" type="button" data-face-capture hidden>Chụp pose hiện tại</button>
                        <button class="button button--secondary" type="button" data-face-manual-fallback hidden>Tiếp tục chụp từng hướng</button>
                        <a class="button button--secondary" data-face-terminal-link target="_blank" rel="noopener" hidden>Mở màn hình chấm công</a>
                        <button class="button button--primary" type="button" data-face-complete disabled hidden>Lưu 5 mẫu</button>
                    </div>
                </div>
            </dialog>
            <p class="notice face-enrollment-result" data-face-result role="status" hidden></p>
        </section>

    <?php endif; ?>
    </section>

    <?php if ($isEdit): ?>
        <dialog class="face-lightbox" data-face-lightbox aria-label="Ảnh mẫu khuôn mặt">
            <div class="face-lightbox-toolbar">
                <span data-face-lightbox-title>Ảnh mẫu khuôn mặt</span>
                <button class="button button--secondary button--small" type="button" data-face-lightbox-close>Đóng</button>
            </div>
            <img data-face-lightbox-image alt="Ảnh mẫu khuôn mặt phóng lớn">
        </dialog>
    <?php endif; ?>
</main>
<script src="/public/js/employee_form.js" defer></script>
<?php if ($isEdit): ?>
    <script src="/public/js/enrollment_ui_helpers.js" defer></script>
    <script src="/public/js/face_enrollment.js?v=20261201_recovery1" defer></script>
<?php endif; ?>
<?php require __DIR__ . '/../layouts/footer.php'; ?>

