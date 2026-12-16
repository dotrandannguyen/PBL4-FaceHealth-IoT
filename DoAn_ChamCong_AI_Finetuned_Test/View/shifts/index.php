<?php require __DIR__ . '/../layouts/header.php'; ?>
<?php $shiftTab = $activeTab ?? 'assignments'; ?>
<?php $showBulkForm = (($_GET['action'] ?? '') === 'bulk_assign_shift') || (($_GET['bulk'] ?? '') === '1'); ?>
<?php $bulkSelectedEmployees = array_map('strval', is_array($bulkFormValues['MaNV'] ?? null) ? $bulkFormValues['MaNV'] : []); ?>
<?php $bulkSelectedWeekdays = array_map('intval', is_array($bulkFormValues['ThuApDung'] ?? null) ? $bulkFormValues['ThuApDung'] : $defaultWeekdays); ?>
<main class="page-container">
    <section class="workspace shift-workspace" aria-label="<?= $shiftTab === 'shifts' ? 'Quản lý ca làm việc' : 'Phân ca nhân viên' ?>">
        <h1 class="visually-hidden"><?= $shiftTab === 'shifts' ? 'Ca làm việc' : 'Phân ca' ?></h1>

    <?php if ($successMessage !== null): ?>
        <div class="notice notice--success" role="status"><?= htmlspecialchars((string)$successMessage, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></div>
    <?php endif; ?>
    <?php if ($error !== null): ?>
        <div class="notice notice--error" role="alert"><?= htmlspecialchars($error, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></div>
    <?php endif; ?>

    <?php if ($shiftTab === 'assignments'): ?>
    <?php
    $weekStart ??= (new DateTimeImmutable($selectedDate))->modify('monday this week');
    $copyPreview ??= null;
    $scheduleUrl = static fn(string $day, array $extra = []): string => htmlspecialchars('/?' . http_build_query(['action' => 'shifts', 'tab' => 'assignments', 'date' => $day] + $extra), ENT_QUOTES, 'UTF-8');
    $weekLast = $weekStart->modify('+6 days');
    ?>
    <section class="workspace-section shift-plan-date" aria-label="Ngày đang phân ca">
        <div class="shift-week-toolbar">
            <div class="shift-week-nav" aria-label="Chuyển lịch tuần">
                <a class="button button--secondary" aria-label="Tuần trước" href="<?= $scheduleUrl($weekStart->modify('-7 days')->format('Y-m-d')) ?>">‹</a>
                <strong><?= $weekStart->format('d/m') ?> – <?= $weekLast->format('d/m/Y') ?></strong>
                <a class="button button--secondary" aria-label="Tuần sau" href="<?= $scheduleUrl($weekStart->modify('+7 days')->format('Y-m-d')) ?>">›</a>
            </div>
        <form class="shift-plan-date-form" method="get" action="/">
            <input type="hidden" name="action" value="shifts">
            <input type="hidden" name="tab" value="assignments">
            <label class="visually-hidden" for="assignment-date">Ngày làm việc</label>
            <input id="assignment-date" type="date" name="date" value="<?= htmlspecialchars($selectedDate, ENT_QUOTES, 'UTF-8') ?>" required>
            <button class="button button--secondary" type="submit">Xem ngày</button>
        </form>
        <a class="button button--primary" href="<?= $scheduleUrl($selectedDate, ['add' => '1']) ?>#shift-editor">+ Phân ca</a>
        </div>
    </section>
    <?php if ($editingAssignmentId !== null || isset($_GET['add']) || isset($_GET['employee']) || $errors !== [] || (string)($formValues['MaNV'] ?? '') !== ''): ?>
    <section id="shift-editor" class="workspace-section shift-assignment-form" aria-label="Phân ca nhân viên">
        <h2 class="shift-plan-form-title"><?= $editingAssignmentId === null ? 'Phân ca' : 'Đổi ca' ?> · <?= (new DateTimeImmutable($selectedDate))->format('d/m/Y') ?></h2>
        <form class="employee-form" method="post" action="/?action=assign_shift">
            <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
            <input type="hidden" name="return_tab" value="assignments">
            <?php if ($editingAssignmentId !== null): ?><input type="hidden" name="MaPhanCa" value="<?= (int)$editingAssignmentId ?>"><?php endif; ?>
            <input type="hidden" name="NgayLamViec" value="<?= htmlspecialchars($selectedDate, ENT_QUOTES, 'UTF-8') ?>">
            <?php if (isset($errors['NgayLamViec'])): ?><p class="field-error" role="alert"><?= htmlspecialchars($errors['NgayLamViec'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></p><?php endif; ?>
            <div class="filter-grid shift-plan-assignment-fields">
                <div class="form-field">
                    <label for="<?= $editingAssignmentId !== null ? 'shift-current-employee' : 'shift-employee' ?>">Nhân viên *</label>
                    <?php
                    $selectedEmployeeId = (string)($formValues['MaNV'] ?? '');
                    $employeeLabel = static fn(array $row): string =>
                        'NV' . str_pad((string)(int)$row['MaNV'], 3, '0', STR_PAD_LEFT) . ' · ' . (string)($row['HoTen'] ?? '');
                    if ($editingAssignmentId !== null):
                        $selectedEmployeeLabel = 'NV' . str_pad($selectedEmployeeId, 3, '0', STR_PAD_LEFT);
                        foreach ($employees as $employee) {
                            if ((string)$employee['MaNV'] === $selectedEmployeeId) {
                                $selectedEmployeeLabel = $employeeLabel($employee);
                                break;
                            }
                        }
                    ?>
                        <input id="shift-current-employee" type="text" value="<?= htmlspecialchars($selectedEmployeeLabel, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>" readonly>
                        <input type="hidden" name="MaNV" value="<?= htmlspecialchars($selectedEmployeeId, ENT_QUOTES, 'UTF-8') ?>">
                    <?php else: ?>
                        <?php if (count($employees) > 10): ?>
                            <div id="shift-employee-filter" class="shift-employee-filter" hidden>
                                <label for="shift-employee-search" class="visually-hidden">Tìm theo mã hoặc tên nhân viên</label>
                                <input id="shift-employee-search" type="search" placeholder="Tìm theo mã hoặc tên…" autocomplete="off" aria-controls="shift-employee">
                                <p id="shift-employee-filter-empty" class="field-error" role="status" hidden>Không có nhân viên trùng từ khóa.</p>
                            </div>
                        <?php endif; ?>
                        <select id="shift-employee" name="MaNV" required aria-invalid="<?= isset($errors['MaNV']) ? 'true' : 'false' ?>"<?= isset($errors['MaNV']) ? ' aria-describedby="shift-employee-error"' : '' ?><?= $employees === [] ? ' disabled' : '' ?>>
                            <option value=""><?= $employees === [] ? 'Chưa có nhân viên' : 'Chọn nhân viên' ?></option>
                            <?php foreach ($employees as $employee): $id = (int)$employee['MaNV']; ?>
                                <option value="<?= $id ?>"<?= $selectedEmployeeId === (string)$id ? ' selected' : '' ?>><?= htmlspecialchars($employeeLabel($employee), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></option>
                            <?php endforeach; ?>
                        </select>
                    <?php endif; ?>
                    <?php if (isset($errors['MaNV'])): ?><p id="shift-employee-error" class="field-error"><?= htmlspecialchars($errors['MaNV'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></p><?php endif; ?>
                </div>
                <div class="form-field">
                    <label for="shift-id">Ca làm việc *</label>
                    <?php
                    $selectedShift = (string)($formValues['MaCa'] ?? '');
                    $selectedShiftIsActive = in_array($selectedShift, array_map(static fn(array $row): string => (string)$row['MaCa'], $availableShifts), true);
                    ?>
                    <select id="shift-id" name="MaCa" required aria-invalid="<?= isset($errors['MaCa']) ? 'true' : 'false' ?>"<?= isset($errors['MaCa']) ? ' aria-describedby="shift-choice-error"' : '' ?><?= $availableShifts === [] ? ' disabled' : '' ?>>
                        <option value=""<?= !$selectedShiftIsActive ? ' selected' : '' ?>><?= $availableShifts === [] ? 'Chưa có ca đang sử dụng' : 'Chọn ca' ?></option>
                        <?php
                        if (!$selectedShiftIsActive && $selectedShift !== ''):
                            foreach ($allShifts as $historicalShift):
                                if ((string)$historicalShift['MaCa'] === $selectedShift): ?>
                                    <option value="<?= (int)$historicalShift['MaCa'] ?>" disabled>
                                        <?= htmlspecialchars((string)$historicalShift['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?> (Ngừng sử dụng)
                                    </option>
                                <?php endif;
                            endforeach;
                        endif;
                        ?>
                        <?php foreach ($availableShifts as $shift): ?>
                            <?php $id = (int)$shift['MaCa']; ?>
                            <option value="<?= $id ?>" <?= (string)($formValues['MaCa'] ?? '') === (string)$id ? 'selected' : '' ?>>
                                <?= htmlspecialchars((string)$shift['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?> (<?= ($shift['LoaiCa'] ?? 'THUONG') === 'TANG_CA' ? 'Tăng ca · ' : 'Ca thường · ' ?><?= htmlspecialchars(substr((string)$shift['GioBatDau'], 0, 5), ENT_QUOTES, 'UTF-8') ?>–<?= htmlspecialchars(substr((string)$shift['GioKetThuc'], 0, 5), ENT_QUOTES, 'UTF-8') ?>)
                            </option>
                        <?php endforeach; ?>
                    </select>
                    <?php if (isset($errors['MaCa'])): ?><p id="shift-choice-error" class="field-error"><?= htmlspecialchars($errors['MaCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></p><?php endif; ?>
                </div>
                <div class="form-actions shift-plan-save">
                <button class="button button--primary" type="submit"<?= $availableShifts === [] || ($editingAssignmentId === null && $employees === []) ? ' disabled' : '' ?>><?= $editingAssignmentId === null ? 'Lưu phân ca' : 'Lưu thay đổi' ?></button>
                <?php if ($editingAssignmentId !== null): ?><a class="button button--secondary button--small" href="/?action=shifts&amp;tab=assignments&amp;date=<?= rawurlencode($selectedDate) ?>">Hủy đổi ca</a><?php endif; ?>
                </div>
            </div>
        </form>
        <?php if ($availableShifts === []): ?><p class="empty-state">Chưa có ca đang sử dụng. <a href="/?action=shifts&amp;tab=shifts">Mở danh mục ca làm việc</a>.</p><?php endif; ?>
        <?php if ($editingAssignmentId === null && $employees === []): ?><p class="empty-state">Chưa có nhân viên để phân ca. <a href="/?action=create">Thêm nhân viên</a>.</p><?php endif; ?>
        <?php if ($editingAssignmentId !== null): ?>
            <form method="post" action="/?action=unassign_shift" class="shift-editor-unassign" onsubmit="return confirm('Hủy phân ca này?')">
                <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                <input type="hidden" name="return_tab" value="assignments">
                <input type="hidden" name="return_date" value="<?= htmlspecialchars($selectedDate, ENT_QUOTES, 'UTF-8') ?>">
                <input type="hidden" name="MaPhanCa" value="<?= (int)$editingAssignmentId ?>">
                <button class="button button--secondary button--small button--danger-text" type="submit">Hủy phân ca</button>
            </form>
        <?php endif; ?>
    </section>

    <?php endif; ?>
    <section class="workspace-section shift-batch-tools" aria-label="Phân ca hàng loạt và sao chép lịch">
        <details class="shift-batch-details" name="shift-plan-tools"<?= $showBulkForm ? ' open' : '' ?>>
            <summary class="button button--secondary">Phân ca hàng loạt</summary>
            <form class="employee-form shift-bulk-form" method="post" action="/?action=bulk_assign_shift">
                <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                <input type="hidden" name="return_tab" value="assignments">
                <input type="hidden" name="return_date" value="<?= htmlspecialchars($selectedDate, ENT_QUOTES, 'UTF-8') ?>">
                <fieldset class="shift-employee-picker">
                    <legend>Nhân viên *</legend>
                    <div class="shift-employee-picker__toolbar">
                        <div class="form-field shift-employee-picker__search">
                            <label for="bulk-employee-search">Tìm theo mã hoặc tên</label>
                            <input id="bulk-employee-search" type="search" placeholder="Ví dụ: NV022 hoặc Nguyễn" autocomplete="off" aria-controls="bulk-employee-options">
                        </div>
                        <div class="shift-employee-picker__actions">
                            <button class="button button--secondary button--small" type="button" id="bulk-select-filtered">Chọn tất cả kết quả</button>
                            <button class="button button--secondary button--small" type="button" id="bulk-clear-filtered">Bỏ chọn kết quả</button>
                        </div>
                        <output class="shift-employee-picker__count" id="bulk-selected-count" aria-live="polite"></output>
                    </div>
                    <div class="shift-employee-options" id="bulk-employee-options">
                        <?php foreach ($employees as $employee): ?>
                            <?php $employeeId = (int)$employee['MaNV']; ?>
                            <label data-employee-option>
                                <input type="checkbox" name="MaNV[]" value="<?= $employeeId ?>" <?= in_array((string)$employeeId, $bulkSelectedEmployees, true) ? 'checked' : '' ?>>
                                <span>NV<?= str_pad((string)$employeeId, 3, '0', STR_PAD_LEFT) ?> · <?= htmlspecialchars((string)$employee['HoTen'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></span>
                            </label>
                        <?php endforeach; ?>
                        <p class="shift-employee-picker__empty" id="bulk-employee-no-results" hidden>Không tìm thấy nhân viên phù hợp.</p>
                    </div>
                </fieldset>
                <div class="filter-grid">
                    <div class="form-field">
                        <label for="bulk-shift-id">Ca làm việc *</label>
                        <select id="bulk-shift-id" name="MaCa" required>
                            <option value="">Chọn ca</option>
                            <?php foreach ($availableShifts as $shift): ?>
                                <option value="<?= (int)$shift['MaCa'] ?>" <?= (string)($bulkFormValues['MaCa'] ?? '') === (string)$shift['MaCa'] ? 'selected' : '' ?>>
                                    <?= htmlspecialchars((string)$shift['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?> (<?= ($shift['LoaiCa'] ?? 'THUONG') === 'TANG_CA' ? 'Tăng ca · ' : 'Ca thường · ' ?><?= htmlspecialchars(substr((string)$shift['GioBatDau'], 0, 5), ENT_QUOTES, 'UTF-8') ?>–<?= htmlspecialchars(substr((string)$shift['GioKetThuc'], 0, 5), ENT_QUOTES, 'UTF-8') ?>)
                                </option>
                            <?php endforeach; ?>
                        </select>
                    </div>
                    <div class="form-field">
                        <label for="bulk-start-date">Từ ngày *</label>
                        <input id="bulk-start-date" type="date" name="TuNgay" value="<?= htmlspecialchars((string)($bulkFormValues['TuNgay'] ?? $selectedDate), ENT_QUOTES, 'UTF-8') ?>" required>
                    </div>
                    <div class="form-field">
                        <label for="bulk-end-date">Đến ngày *</label>
                        <input id="bulk-end-date" type="date" name="DenNgay" value="<?= htmlspecialchars((string)($bulkFormValues['DenNgay'] ?? $bulkEndDate), ENT_QUOTES, 'UTF-8') ?>" required>
                    </div>
                </div>
                <fieldset class="shift-weekday-picker">
                    <legend>Ngày áp dụng *</legend>
                    <div class="shift-weekday-options">
                        <?php foreach ([1 => 'T2', 2 => 'T3', 3 => 'T4', 4 => 'T5', 5 => 'T6', 6 => 'T7', 7 => 'CN'] as $weekday => $label): ?>
                            <label><input type="checkbox" name="ThuApDung[]" value="<?= $weekday ?>" <?= in_array($weekday, $bulkSelectedWeekdays, true) ? 'checked' : '' ?>> <?= $label ?></label>
                        <?php endforeach; ?>
                    </div>
                </fieldset>
                <div class="form-actions"><button class="button button--primary" type="submit">Phân ca hàng loạt</button></div>
            </form>
        </details>

        <details class="shift-batch-details" id="shift-copy" name="shift-plan-tools"<?= is_array($copyPreview) ? ' open' : '' ?>>
            <summary class="button button--secondary">Sao chép lịch tuần</summary>
            <form class="employee-form shift-copy-week-form" id="shift-copy-preview-form" method="post" action="/?action=copy_week_shifts">
                <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                <input type="hidden" name="return_tab" value="assignments">
                <input type="hidden" name="return_date" value="<?= htmlspecialchars($selectedDate, ENT_QUOTES, 'UTF-8') ?>">
                <div class="filter-grid">
                    <div class="form-field">
                        <label for="source-week">Tuần nguồn, bắt đầu thứ Hai *</label>
                        <input id="source-week" type="date" name="TuanNguon" value="<?= htmlspecialchars($copyPreview['source'] ?? $currentWeekStart, ENT_QUOTES, 'UTF-8') ?>" required>
                    </div>
                    <div class="form-field">
                        <label for="target-week">Tuần đích, bắt đầu thứ Hai *</label>
                        <input id="target-week" type="date" name="TuanDich" value="<?= htmlspecialchars($copyPreview['target'] ?? $nextWeekStart, ENT_QUOTES, 'UTF-8') ?>" required>
                    </div>
                </div>
                <div class="form-actions"><button class="button button--secondary" type="submit" name="copy_mode" value="preview">Xem trước</button></div>
            </form>
            <?php if (is_array($copyPreview)): ?>
                <div class="shift-copy-preview" id="shift-copy-preview" aria-label="Xem trước sao chép lịch">
                    <strong><?= (int)$copyPreview['rows'] - count($copyPreview['skipped']) ?> ca dự kiến thêm · <?= count($copyPreview['skipped']) ?> ca sẽ bỏ qua</strong>
                    <?php if ($copyPreview['skipped'] !== []): ?>
                        <ul>
                        <?php foreach ($copyPreview['skipped'] as $skip): ?>
                            <li><?= (new DateTimeImmutable($skip['date']))->format('d/m') ?> · <?= htmlspecialchars((string)$skip['employee'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?> · <?= htmlspecialchars((string)$skip['shift'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?> · <?= htmlspecialchars((string)($skip['reason'] ?? 'Ngày đích đã có ca'), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></li>
                        <?php endforeach; ?>
                        </ul>
                    <?php endif; ?>
                    <?php if ((int)$copyPreview['rows'] > count($copyPreview['skipped'])): ?>
                        <form class="employee-form" method="post" action="/?action=copy_week_shifts">
                            <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                            <input type="hidden" name="return_tab" value="assignments">
                            <input type="hidden" name="return_date" value="<?= htmlspecialchars($copyPreview['target'], ENT_QUOTES, 'UTF-8') ?>">
                            <input type="hidden" name="TuanNguon" value="<?= htmlspecialchars($copyPreview['source'], ENT_QUOTES, 'UTF-8') ?>">
                            <input type="hidden" name="TuanDich" value="<?= htmlspecialchars($copyPreview['target'], ENT_QUOTES, 'UTF-8') ?>">
                            <input type="hidden" name="copy_preview_token" value="<?= htmlspecialchars($copyPreview['token'], ENT_QUOTES, 'UTF-8') ?>">
                            <button class="button button--primary" type="submit" name="copy_mode" value="confirm">Xác nhận sao chép</button>
                        </form>
                    <?php endif; ?>
                </div>
            <?php endif; ?>
        </details>
    </section>

    <?php require __DIR__ . '/week.php'; ?>
    <dialog id="shift-quick-add" class="shift-quick-dialog" aria-labelledby="shift-quick-title">
        <div class="shift-quick-heading">
            <h2 id="shift-quick-title">Phân ca</h2>
            <p><strong id="shift-quick-employee-label"></strong> · <span id="shift-quick-date-label"></span></p>
        </div>
        <form class="employee-form" method="post" action="/?action=assign_shift">
            <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
            <input type="hidden" name="return_tab" value="assignments">
            <input type="hidden" name="MaNV" id="shift-quick-employee-id">
            <input type="hidden" name="NgayLamViec" id="shift-quick-date">
            <div class="form-field">
                <label for="shift-quick-choice">Ca làm việc</label>
                <select name="MaCa" id="shift-quick-choice" required<?= $availableShifts === [] ? ' disabled' : '' ?>>
                    <option value="">Chọn ca làm việc</option>
                    <?php foreach ($availableShifts as $shift): ?>
                        <option value="<?= (int)$shift['MaCa'] ?>"><?= htmlspecialchars((string)$shift['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>
                        (<?= htmlspecialchars(substr((string)$shift['GioBatDau'], 0, 5), ENT_QUOTES, 'UTF-8') ?>–<?= htmlspecialchars(substr((string)$shift['GioKetThuc'], 0, 5), ENT_QUOTES, 'UTF-8') ?>)</option>
                    <?php endforeach; ?>
                </select>
            </div>
            <?php if ($availableShifts === []): ?><p>Chưa có ca để chọn. <a href="/?action=shifts&amp;tab=shifts">Mở danh mục ca làm việc</a>.</p><?php endif; ?>
            <div class="form-actions">
                <button class="button button--secondary" type="button" id="shift-quick-cancel">Đóng</button>
                <button class="button button--primary" type="submit"<?= $availableShifts === [] ? ' disabled' : '' ?>>Lưu phân ca</button>
            </div>
        </form>
    </dialog>
    <section class="workspace-section shift-mobile-roster" aria-label="Danh sách phân ca trong ngày">
        <nav class="shift-day-tabs" aria-label="Chọn ngày trong tuần">
            <?php foreach ($weekDays as $dayIndex => $day):
                $key = $day->format('Y-m-d'); ?>
                <a href="<?= $scheduleUrl($key) ?>"<?= $key === $selectedDate ? ' aria-current="date"' : '' ?>>
                    <span><?= $dayLabels[$dayIndex] ?></span><strong><?= $day->format('d') ?></strong>
                </a>
            <?php endforeach; ?>
        </nav>
        <div class="shift-plan-list-heading">
            <h2>Lịch phân ca</h2>
            <span class="shift-plan-count"><?= count($assignments) ?> phân ca</span>
        </div>
        <?php if ($error === null && $assignments === []): ?>
            <div class="empty-state">Chưa có nhân viên được phân ca trong ngày này.</div>
        <?php elseif ($assignments !== []): ?>
            <div class="table-scroll">
                <table class="employee-table data-table">
                    <caption class="visually-hidden">Phân ca nhân viên ngày <?= htmlspecialchars($selectedDate, ENT_QUOTES, 'UTF-8') ?></caption>
                    <thead><tr><th>Mã nhân viên</th><th>Họ tên</th><th>Ca</th><th>Thời gian</th><th>Thao tác</th></tr></thead>
                    <tbody>
                    <?php foreach ($assignments as $assignment): ?>
                        <?php $id = (int)$assignment['MaNV']; ?>
                        <tr>
                            <td data-label="Mã nhân viên"><span class="employee-code">NV<?= str_pad((string)$id, 3, '0', STR_PAD_LEFT) ?></span></td>
                            <td data-label="Họ tên"><?= htmlspecialchars((string)($assignment['HoTen'] ?? ''), ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></td>
                            <td data-label="Ca làm việc"><?= htmlspecialchars((string)$assignment['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></td>
                            <td data-label="Thời gian"><?= htmlspecialchars(substr((string)$assignment['GioBatDau'], 0, 5), ENT_QUOTES, 'UTF-8') ?>–<?= htmlspecialchars(substr((string)$assignment['GioKetThuc'], 0, 5), ENT_QUOTES, 'UTF-8') ?></td>
                            <td class="shift-actions" data-label="Thao tác">
                                <a class="button button--secondary button--small" href="/?action=shifts&amp;tab=assignments&amp;date=<?= rawurlencode($selectedDate) ?>&amp;edit_assignment=<?= (int)$assignment['MaPhanCa'] ?>">Đổi ca</a>
                                <form method="post" action="/?action=unassign_shift" class="inline-action-form">
                                    <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                                    <input type="hidden" name="return_tab" value="assignments">
                                    <input type="hidden" name="return_date" value="<?= htmlspecialchars($selectedDate, ENT_QUOTES, 'UTF-8') ?>">
                                    <input type="hidden" name="MaPhanCa" value="<?= (int)$assignment['MaPhanCa'] ?>">
                                    <button class="button button--secondary button--small button--danger-text" type="submit">Hủy phân ca</button>
                                </form>
                            </td>
                        </tr>
                    <?php endforeach; ?>
                    </tbody>
                </table>
            </div>
        <?php endif; ?>
    </section>
    <?php else: ?>

    <section class="workspace-section" aria-label="Danh mục ca làm việc">
        <div class="workspace-toolbar shift-catalog-toolbar">
            <h2 class="visually-hidden">Danh mục ca làm việc</h2>
            <span class="count-label" aria-label="<?= count($allShifts) ?> ca làm việc"><?= count($allShifts) ?> ca</span>
        </div>
        <?php if ($editingShiftId !== null): ?>
            <div class="shift-edit-form">
                <div class="section-heading">
                    <div>
                        <h3>Sửa ca CA<?= str_pad((string)$editingShiftId, 3, '0', STR_PAD_LEFT) ?></h3>
                        <?php if ($shiftTimeLocked): ?>
                            <p class="field-hint">Ca này đã phát sinh dữ liệu chấm công; không thể đổi khung giờ.</p>
                        <?php endif; ?>
                    </div>
                </div>
                <form class="employee-form" method="post" action="/?action=update_shift">
                    <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                    <input type="hidden" name="return_tab" value="shifts">
                    <input type="hidden" name="MaCa" value="<?= (int)$editingShiftId ?>">
                    <input type="hidden" name="return_date" value="<?= htmlspecialchars($selectedDate, ENT_QUOTES, 'UTF-8') ?>">
                    <div class="filter-grid">
                        <div class="form-field">
                            <label for="shift-type-edit">Loại ca *</label>
                            <select id="shift-type-edit" name="LoaiCa" required>
                                <option value="THUONG" <?= ($shiftFormValues['LoaiCa'] ?? 'THUONG') === 'THUONG' ? 'selected' : '' ?>>Ca thường</option>
                                <option value="TANG_CA" <?= ($shiftFormValues['LoaiCa'] ?? 'THUONG') === 'TANG_CA' ? 'selected' : '' ?>>Ca tăng ca</option>
                            </select>
                        </div>
                        <div class="form-field">
                            <label for="shift-name-edit">Tên ca *</label>
                            <input id="shift-name-edit" name="TenCa" maxlength="100" required value="<?= htmlspecialchars((string)$shiftFormValues['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>" aria-invalid="<?= isset($shiftErrors['TenCa']) ? 'true' : 'false' ?>">
                            <?php if (isset($shiftErrors['TenCa'])): ?><p class="field-error"><?= htmlspecialchars($shiftErrors['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></p><?php endif; ?>
                        </div>
                        <div class="form-field">
                            <label for="shift-start-edit">Giờ bắt đầu *</label>
                            <input id="shift-start-edit" type="time" step="1" name="GioBatDau" required value="<?= htmlspecialchars(substr((string)$shiftFormValues['GioBatDau'], 0, 8), ENT_QUOTES, 'UTF-8') ?>" <?= $shiftTimeLocked ? 'readonly' : '' ?> aria-invalid="<?= isset($shiftErrors['GioBatDau']) ? 'true' : 'false' ?>">
                            <?php if (isset($shiftErrors['GioBatDau'])): ?><p class="field-error"><?= htmlspecialchars($shiftErrors['GioBatDau'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></p><?php endif; ?>
                        </div>
                        <div class="form-field">
                            <label for="shift-end-edit">Giờ kết thúc *</label>
                            <input id="shift-end-edit" type="time" step="1" name="GioKetThuc" required value="<?= htmlspecialchars(substr((string)$shiftFormValues['GioKetThuc'], 0, 8), ENT_QUOTES, 'UTF-8') ?>" <?= $shiftTimeLocked ? 'readonly' : '' ?> aria-invalid="<?= isset($shiftErrors['GioKetThuc']) ? 'true' : 'false' ?>">
                            <?php if (isset($shiftErrors['GioKetThuc'])): ?><p class="field-error"><?= htmlspecialchars($shiftErrors['GioKetThuc'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></p><?php endif; ?>
                        </div>
                    </div>
                    <div class="form-actions">
                        <button class="button button--primary" type="submit">Lưu thay đổi</button>
                        <a class="button button--secondary button--small" href="/?action=shifts&amp;tab=shifts&amp;date=<?= rawurlencode($selectedDate) ?>">Hủy</a>
                    </div>
                </form>
            </div>
        <?php else: ?>
            <details class="shift-create-details" <?= array_key_exists('_NormalizedStart', $shiftFormValues) ? 'open' : '' ?>>
                <summary class="button button--primary">+ Thêm ca</summary>
                <form class="employee-form shift-create-form" method="post" action="/?action=create_shift">
                    <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                    <input type="hidden" name="return_tab" value="shifts">
                    <input type="hidden" name="return_date" value="<?= htmlspecialchars($selectedDate, ENT_QUOTES, 'UTF-8') ?>">
                    <div class="filter-grid">
                        <div class="form-field">
                            <label for="shift-type-new">Loại ca *</label>
                            <select id="shift-type-new" name="LoaiCa" required>
                                <option value="THUONG" <?= ($shiftFormValues['LoaiCa'] ?? 'THUONG') === 'THUONG' ? 'selected' : '' ?>>Ca thường</option>
                                <option value="TANG_CA" <?= ($shiftFormValues['LoaiCa'] ?? 'THUONG') === 'TANG_CA' ? 'selected' : '' ?>>Ca tăng ca</option>
                            </select>
                        </div>
                        <div class="form-field">
                            <label for="shift-name-new">Tên ca *</label>
                            <input id="shift-name-new" name="TenCa" maxlength="100" required value="<?= htmlspecialchars((string)$shiftFormValues['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?>" aria-invalid="<?= isset($shiftErrors['TenCa']) ? 'true' : 'false' ?>">
                            <?php if (isset($shiftErrors['TenCa'])): ?><p class="field-error"><?= htmlspecialchars($shiftErrors['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></p><?php endif; ?>
                        </div>
                        <div class="form-field">
                            <label for="shift-start-new">Giờ bắt đầu *</label>
                            <input id="shift-start-new" type="time" step="1" name="GioBatDau" required value="<?= htmlspecialchars(substr((string)$shiftFormValues['GioBatDau'], 0, 8), ENT_QUOTES, 'UTF-8') ?>" aria-invalid="<?= isset($shiftErrors['GioBatDau']) ? 'true' : 'false' ?>">
                            <?php if (isset($shiftErrors['GioBatDau'])): ?><p class="field-error"><?= htmlspecialchars($shiftErrors['GioBatDau'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></p><?php endif; ?>
                        </div>
                        <div class="form-field">
                            <label for="shift-end-new">Giờ kết thúc *</label>
                            <input id="shift-end-new" type="time" step="1" name="GioKetThuc" required value="<?= htmlspecialchars(substr((string)$shiftFormValues['GioKetThuc'], 0, 8), ENT_QUOTES, 'UTF-8') ?>" aria-invalid="<?= isset($shiftErrors['GioKetThuc']) ? 'true' : 'false' ?>">
                            <?php if (isset($shiftErrors['GioKetThuc'])): ?><p class="field-error"><?= htmlspecialchars($shiftErrors['GioKetThuc'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></p><?php endif; ?>
                        </div>
                    </div>
                    <div class="form-actions"><button class="button button--primary" type="submit">Tạo ca làm việc</button></div>
                </form>
            </details>
        <?php endif; ?>

        <?php if ($allShifts === []): ?>
            <div class="empty-state">Chưa có ca làm việc được khai báo.</div>
        <?php else: ?>
            <div class="table-scroll">
                <table class="employee-table data-table">
                    <caption class="visually-hidden">Danh mục ca làm việc</caption>
                    <thead><tr><th>Mã ca</th><th>Tên ca</th><th>Loại ca</th><th>Bắt đầu</th><th>Kết thúc</th><th>Trạng thái</th><th>Sử dụng</th><th>Thao tác</th></tr></thead>
                    <tbody><?php foreach ($allShifts as $shift): ?>
                        <?php
                        $shiftId = (int)$shift['MaCa'];
                        $hasUsage = (int)$shift['SoPhanCa'] > 0 || (int)$shift['SoChamCong'] > 0;
                        ?>
                        <tr>
                            <td data-label="Mã ca">CA<?= str_pad((string)$shiftId, 3, '0', STR_PAD_LEFT) ?></td>
                            <td data-label="Tên ca"><?= htmlspecialchars((string)$shift['TenCa'], ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8') ?></td>
                            <td data-label="Loại ca"><?= ($shift['LoaiCa'] ?? 'THUONG') === 'TANG_CA' ? 'Tăng ca' : 'Ca thường' ?></td>
                            <td data-label="Bắt đầu"><?= htmlspecialchars(substr((string)$shift['GioBatDau'], 0, 5), ENT_QUOTES, 'UTF-8') ?></td>
                            <td data-label="Kết thúc"><?= htmlspecialchars(substr((string)$shift['GioKetThuc'], 0, 5), ENT_QUOTES, 'UTF-8') ?></td>
                            <td data-label="Trạng thái"><?= (int)$shift['TrangThai'] === 1 ? 'Đang sử dụng' : 'Ngừng sử dụng' ?></td>
                            <td data-label="Đang được dùng"><?= (int)$shift['SoPhanCa'] ?> phân ca · <?= (int)$shift['SoChamCong'] ?> lượt chấm công</td>
                            <td class="shift-actions" data-label="Thao tác">
                                <a class="button button--secondary button--small" href="/?action=shifts&amp;tab=shifts&amp;date=<?= rawurlencode($selectedDate) ?>&amp;edit_shift=<?= $shiftId ?>">Sửa</a>
                                <?php if (!$hasUsage): ?>
                                    <form method="post" action="/?action=delete_shift" class="inline-action-form" onsubmit="return confirm('Bạn có chắc muốn xóa ca này?')">
                                        <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                                        <input type="hidden" name="return_tab" value="shifts">
                                        <input type="hidden" name="MaCa" value="<?= $shiftId ?>">
                                        <button class="button button--secondary button--small button--danger-text" type="submit">Xóa</button>
                                    </form>
                                <?php elseif ((int)$shift['TrangThai'] === 1): ?>
                                    <form method="post" action="/?action=disable_shift" class="inline-action-form" onsubmit="return confirm('Bạn có chắc muốn ngừng sử dụng ca này?')">
                                        <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                                        <input type="hidden" name="return_tab" value="shifts">
                                        <input type="hidden" name="MaCa" value="<?= $shiftId ?>">
                                        <button class="button button--secondary button--small" type="submit">Ngừng sử dụng</button>
                                    </form>
                                <?php else: ?>
                                    <form method="post" action="/?action=enable_shift" class="inline-action-form">
                                        <input type="hidden" name="_csrf_token" value="<?= htmlspecialchars($csrfToken, ENT_QUOTES, 'UTF-8') ?>">
                                        <input type="hidden" name="return_tab" value="shifts">
                                        <input type="hidden" name="MaCa" value="<?= $shiftId ?>">
                                        <button class="button button--secondary button--small" type="submit">Kích hoạt lại</button>
                                    </form>
                                <?php endif; ?>
                            </td>
                        </tr>
                    <?php endforeach; ?></tbody>
                </table>
            </div>
        <?php endif; ?>
    </section>
    <?php endif; ?>
    </section>
</main>
<?php if ($shiftTab === 'assignments'): ?><script src="/public/js/shift_assignment.js?v=<?= $assetVersion('public/js/shift_assignment.js') ?>" defer></script><?php endif; ?>
<?php require __DIR__ . '/../layouts/footer.php'; ?>
