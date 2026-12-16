<?php
declare(strict_types=1);
$h = static fn($value): string => htmlspecialchars((string)$value, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
$dayNumber = static function ($value): string {
    $amount = (float)$value;
    $rounded = round($amount, 2);
    return (abs($amount - $rounded) > 1e-9 ? '≈' : '') .
        rtrim(rtrim(number_format($rounded, 2, ',', ''), '0'), ',');
};
$dateLabel = static fn(string $value): string => preg_match('/^(\d{4})-(\d{2})-(\d{2})$/D', $value, $m) ? "$m[3]/$m[2]/$m[1]" : $value;
$correctionOptions = $correctionOptions ?? [];
$url = static fn(string $t): string => '/?' . http_build_query(['action'=>'leave', 'tab'=>$t, 'year'=>$year]);
$shiftLabel = static function (string $start, string $end) use ($dateLabel): string {
    if ($start === '' || $end === '') return '';
    $first = substr($start, 0, 10);
    $last = substr($end, 0, 10);
    return $dateLabel($first) . ' · ' . substr($start, 11, 5) . ' – ' .
        ($first === $last ? '' : $dateLabel($last) . ' ') . substr($end, 11, 5);
};
$current = $url($tab);
$isAdmin = $role === 'admin';
$items = ['requests'=>'Yêu cầu','calendar'=>'Lịch nghỉ chung','leave'=>'Phép năm'];
$balances = $balances ?? [];
$flash = $flash ?? null;
$statuses = ['pending'=>'Chờ duyệt','approved'=>'Đã duyệt','rejected'=>'Từ chối','cancelled'=>'Đã hủy'];
$employees = $state['employees'] ?? [];
$requests = array_values(array_filter($state['requests'] ?? [], static fn(array $r): bool => $isAdmin || (int)$r['emp'] === (int)$emp));
usort($requests, static fn(array $a, array $b): int => (($a['status'] !== 'pending') <=> ($b['status'] !== 'pending')) ?: ($b['id'] <=> $a['id']));
$pending = count(array_filter($requests, static fn(array $r): bool => $r['status'] === 'pending'));
$hidden = static function (string $action) use ($h, $csrf): void {
    echo '<input type="hidden" name="action" value="' . $h($action) . '">';
    echo '<input type="hidden" name="_csrf_token" value="' . $h($csrf) . '">';
};
$person = static fn($id): string => $employees[$id] ?? 'Nhân viên';
$balance = $balances[$emp] ?? ['quota'=>0,'used'=>0,'remaining'=>0];
$annualDefaults = $annualDefaults ?? [];
$cutoff = (int)$year < (int)substr($today, 0, 4) ? $year . '-12-31' :
    ((int)$year === (int)substr($today, 0, 4) ? $today : '');
$annualInput = static function ($id) use ($balances, $annualDefaults, $cutoff): array {
    $data = $balances[$id]['policy'] ?? $annualDefaults[$id] ?? [];
    return [
        'hired_on'=>(string)($data['hired_on'] ?? ''),
        'as_of'=>(string)($data['as_of'] ?? $cutoff),
        'base_days'=>(int)($data['base_days'] ?? 12),
        'eligible_months'=>(string)($data['eligible_months'] ?? ''),
    ];
};
$firstAnnual = $annualInput(array_key_first($employees));
$policySummary = static function (?array $policy) use ($dayNumber): string {
    if (!$policy) return 'Chưa tính theo quy tắc';
    $extra = (int)$policy['seniority_days'];
    $quota = isset($policy['quota_twelfths']) ? $policy['quota_twelfths'] / 12 : $policy['quota'];
    return $dayNumber($policy['base_days']) . ' ngày cơ bản' .
        ($extra ? ' + ' . $dayNumber($extra) . ' ngày thâm niên' : '') .
        ' · ' . (int)$policy['eligible_months'] . '/12 tháng → ' . $dayNumber($quota) . ' ngày';
};
$holidays = array_filter($state['holidays'] ?? [], static fn($value, $date): bool => str_starts_with((string)$date, $year . '-'), ARRAY_FILTER_USE_BOTH);
ksort($holidays);
?>
<?php require __DIR__ . '/../layouts/header.php'; ?>
<main class="page-container leave-page">
    <section class="workspace leave-workspace" aria-labelledby="leave-page-title">
      <h1 class="visually-hidden" id="leave-page-title"><?= $isAdmin ? 'Nghỉ &amp; yêu cầu' : 'Yêu cầu của tôi' ?></h1>
      <div class="leave-toolbar">
        <nav class="leave-tabs" aria-label="Nghỉ và yêu cầu">
          <?php foreach ($items as $key => $label): ?>
            <a href="<?= $h($url($key)) ?>" <?= $key === $tab ? 'aria-current="page"' : '' ?>><?= $h($label) ?>
              <?php if ($key === 'requests' && $pending > 0): ?>
                <span class="leave-tag pending" aria-label="<?= $pending ?> chờ duyệt"><?= $pending ?></span>
              <?php endif; ?>
            </a>
          <?php endforeach; ?>
        </nav>
        <?php if ($available && $tab !== 'requests'): ?>
          <form method="get" action="/" class="leave-year" aria-label="Chọn năm">
            <input type="hidden" name="action" value="leave">
            <input type="hidden" name="tab" value="<?= $h($tab) ?>">
            <label for="leave-year" class="visually-hidden">Năm</label>
            <input id="leave-year" type="number" name="year" min="2020" max="2100" value="<?= $h($year) ?>" step="1" required>
            <button type="submit" class="button button--secondary">Xem</button>
          </form>
        <?php endif; ?>
      </div>
      <?php if (!$available): ?>
        <div class="notice notice--error" role="alert">Tính năng nghỉ và yêu cầu chưa được bật. Vui lòng liên hệ quản trị viên.</div>
      <?php else: ?>
        <?php if ($flash): ?>
          <div class="notice <?= $flash['type'] === 'ok' ? 'notice--success' : 'notice--error' ?>" role="<?= $flash['type'] === 'ok' ? 'status' : 'alert' ?>"><?= $h($flash['text']) ?></div>
        <?php endif; ?>
        <?php if ($tab === 'calendar'): ?>
          <?php if ($isAdmin): ?>
          <section class="workspace-section leave-panel" aria-labelledby="add-holiday">
            <h2 id="add-holiday">Thêm hoặc cập nhật ngày nghỉ</h2>
            <form method="post" action="<?= $h($current) ?>" class="leave-form-grid">
              <?php $hidden('holiday_save'); ?>
              <label>Ngày nghỉ <input type="date" name="date" min="<?= $h($year) ?>-01-01" max="<?= $h($year) ?>-12-31" value="<?= $h(substr($today, 0, 4) === (string)$year ? $today : '') ?>" required></label>
              <label>Tên ngày nghỉ <input name="name" placeholder="Ví dụ: Quốc khánh" maxlength="100" required></label>
              <div class="form-action"><button type="submit" class="button button--primary">Lưu ngày nghỉ</button></div>
            </form>
            <p class="leave-hint">Ngày nghỉ chung không trừ phép năm. Ca được phân làm ngày nghỉ vẫn chấm công như thường.</p>
          </section>
          <?php endif; ?>
          <section class="workspace-section leave-panel" aria-labelledby="holiday-list">
            <h2 id="holiday-list">Ngày nghỉ trong năm</h2>
            <?php if (!$holidays): ?><p class="leave-empty">Chưa có ngày nghỉ chung trong năm này.</p>
            <?php else: ?><div class="table-scroll"><table class="data-table leave-table">
              <thead><tr><th scope="col">Ngày</th><th scope="col">Tên ngày nghỉ</th><?php if ($isAdmin): ?><th scope="col">Thao tác</th><?php endif; ?></tr></thead>
              <tbody>
                <?php foreach ($holidays as $date => $holiday): ?>
                  <tr><td class="numeric"><?= $h($dateLabel((string)$date)) ?></td><td><?= $h($holiday['name']) ?></td>
                  <?php if ($isAdmin): ?><td><form method="post" action="<?= $h($current) ?>" class="leave-inline" data-confirm="Xóa ngày nghỉ chung này?">
                    <?php $hidden('holiday_delete'); ?><input type="hidden" name="date" value="<?= $h($date) ?>"><button type="submit" class="button button--danger">Xóa</button>
                  </form></td><?php endif; ?>
                  </tr>
                <?php endforeach; ?>
              </tbody>
            </table></div><?php endif; ?>
          </section>

        <?php elseif ($tab === 'leave'): ?>
          <?php if ($isAdmin): ?>
          <section class="workspace-section leave-panel" aria-labelledby="grant-leave">
            <h2 id="grant-leave">Tính phép năm</h2>
            <form method="post" action="<?= $h($current) ?>" class="leave-form-grid annual-grid" id="annual-form">
              <?php $hidden('quota_calculate'); ?><input type="hidden" name="year" value="<?= $h($year) ?>">
              <label>Nhân viên <select name="employee" id="annual-employee" required>
                <?php foreach ($employees as $id => $name): $inputs = $annualInput($id); ?>
                  <option value="<?= $h($id) ?>" data-hired-on="<?= $h($inputs['hired_on']) ?>"
                    data-base-days="<?= $h($inputs['base_days']) ?>" data-months="<?= $h($inputs['eligible_months']) ?>"
                    data-as-of="<?= $h($inputs['as_of']) ?>"><?= $h($name) ?></option>
                <?php endforeach; ?>
              </select></label>
              <label>Ngày bắt đầu làm việc tại đơn vị
                <input type="date" name="hired_on" value="<?= $h($firstAnnual['hired_on']) ?>" required>
              </label>
              <label>Mức phép cơ bản
                <select name="base_days" required>
                  <option value="12" <?= $firstAnnual['base_days'] === 12 ? 'selected' : '' ?>>12 ngày · Điều kiện bình thường</option>
                  <option value="14" <?= $firstAnnual['base_days'] === 14 ? 'selected' : '' ?>>14 ngày · Nhóm áp dụng mức 14</option>
                  <option value="16" <?= $firstAnnual['base_days'] === 16 ? 'selected' : '' ?>>16 ngày · Công việc đặc biệt nặng nhọc</option>
                </select>
              </label>
              <label>Tháng đủ điều kiện
                <input type="number" name="eligible_months" min="0" max="12" step="1" value="<?= $h($firstAnnual['eligible_months']) ?>" aria-describedby="eligible-help" required>
              </label>
              <label>Ngày chốt
                <input type="date" name="as_of" min="<?= $h($year) ?>-01-01" max="<?= $h($year) ?>-12-31" value="<?= $h($firstAnnual['as_of']) ?>" required>
              </label>
              <div class="form-action"><button type="submit" class="button button--primary">Tính và lưu phép năm</button></div>
              <details class="annual-help leave-wide" id="eligible-help">
                <summary>Cách xác định tháng đủ điều kiện</summary>
                <p>Với tháng làm việc chưa đủ, tính nếu số ngày làm việc cộng số ngày nghỉ hưởng lương đạt ít nhất 50% số ngày làm việc bình thường trong tháng. Quản trị xác nhận số tháng trước khi lưu.</p>
              </details>
            </form>
          </section>
          <section class="workspace-section leave-panel" aria-labelledby="leave-list">
            <h2 id="leave-list">Số dư theo nhân viên</h2>
            <div class="table-scroll"><table class="data-table leave-table annual-balances">
              <thead><tr><th scope="col">Nhân viên</th><th scope="col">Được cấp</th><th scope="col">Đã dùng</th><th scope="col">Còn lại</th></tr></thead>
              <tbody><?php foreach ($employees as $id => $name): $b = $balances[$id] ?? ['quota'=>0,'used'=>0,'remaining'=>0]; $policy = $b['policy'] ?? null; ?>
                <tr>
                  <th scope="row">
                    <span><?= $h($name) ?></span>
                    <span class="policy-detail"><?= $h($policySummary($policy)) ?></span>
                    <?php if ($policy): ?><span class="policy-detail"><?= $h($policy['seniority_years']) ?> năm thâm niên · Chốt <?= $h($dateLabel((string)$policy['as_of'])) ?></span><?php endif; ?>
                  </th>
                  <td class="numeric"><?= $h($dayNumber($b['quota'])) ?> ngày</td><td class="numeric"><?= $h($dayNumber($b['used'])) ?> ngày</td><td class="numeric"><strong><?= $h($dayNumber($b['remaining'])) ?> ngày</strong></td>
                </tr>
              <?php endforeach; ?></tbody>
            </table></div>
          </section>
          <?php else: ?>
            <section class="workspace-section leave-panel" aria-labelledby="my-leave">
              <h2 id="my-leave">Số dư phép năm</h2>
              <div class="leave-stats">
                <?php foreach (['quota'=>'Được cấp','used'=>'Đã dùng','remaining'=>'Còn lại'] as $key => $label): ?>
                  <div class="leave-stat <?= $key === 'remaining' ? 'stat-active' : '' ?>"><span><?= $h($label) ?></span><strong><?= $h($dayNumber($balance[$key])) ?> <small>ngày</small></strong></div>
                <?php endforeach; ?>
              </div>
              <?php $policy = $balance['policy'] ?? null; ?>
              <div class="policy-card">
                <strong><?= $h($policySummary($policy)) ?></strong>
                <?php if ($policy): ?><span class="policy-detail"><?= $h($policy['seniority_years']) ?> năm thâm niên · Chốt <?= $h($dateLabel((string)$policy['as_of'])) ?></span><?php endif; ?>
              </div>
              <p><a class="button button--primary" href="<?= $h($url('requests')) ?>#new-request">Gửi đơn nghỉ phép</a></p>
            </section>
          <?php endif; ?>

        <?php elseif ($tab === 'requests'): ?>
          <?php if (!$isAdmin): ?>
            <section class="workspace-section leave-panel" id="new-request" aria-labelledby="create-request">
              <h2 id="create-request">Tạo yêu cầu</h2>
              <form method="post" action="<?= $h($current) ?>" id="request-form" class="leave-form-grid">
                <?php $hidden('request_send'); ?>
                <label>Loại yêu cầu <select id="request-type" name="type">
                  <option value="leave">Nghỉ phép năm</option>
                  <option value="correction">Bổ sung chấm công</option>
                </select></label>
                <label id="leave-start">Từ ngày <input type="date" name="from" value="<?= $h($today) ?>" required></label>
                <label id="leave-end">Đến ngày <input type="date" name="to" value="<?= $h($today) ?>" required></label>
                <div id="correction-times" class="correction-fields leave-wide" hidden>
                  <?php if (!$correctionOptions): ?>
                    <p class="leave-hint">Không có ca nào thiếu giờ chấm công để bổ sung.</p>
                  <?php else: ?>
                    <label>Ca cần bổ sung <select name="shift_id" disabled>
                      <option value="">Chọn ca làm việc</option>
                      <?php foreach ($correctionOptions as $option): ?>
                        <option value="<?= $h($option['id']) ?>" data-in="<?= $h($option['in']) ?>" data-out="<?= $h($option['out']) ?>">
                          <?= $h($shiftLabel((string)$option['start_at'], (string)$option['end_at'])) ?>
                        </option>
                      <?php endforeach; ?>
                    </select></label>
                    <p id="existing-punches" class="leave-hint small-line" aria-live="polite">Chọn ca để xem giờ đã ghi nhận.</p>
                    <div class="form-split">
                      <label>Giờ vào cần bổ sung <input type="time" name="time_in" disabled></label>
                      <label>Giờ ra cần bổ sung <input type="time" name="time_out" disabled></label>
                    </div>
                  <?php endif; ?>
                </div>
                <label class="leave-wide">Lý do <textarea name="reason" rows="2" maxlength="300" placeholder="Nhập lý do" required></textarea></label>
                <div class="form-action leave-wide"><button type="submit" class="button button--primary" id="send-request">Gửi yêu cầu</button></div>
              </form>
            </section>
          <?php endif; ?>
          <section class="workspace-section leave-panel" aria-labelledby="requests-list">
            <h2 id="requests-list"><?= $isAdmin ? 'Danh sách yêu cầu' : 'Đã gửi' ?><?php if ($pending): ?> <span class="leave-tag pending"><?= $pending ?> chờ duyệt</span><?php endif; ?></h2>
            <?php if (!$requests): ?><p class="leave-empty">Chưa có yêu cầu nào.</p>
            <?php else: ?>
            <div class="request-list">
              <?php foreach ($requests as $r):
                $isLeave = $r['type'] === 'leave';
                $range = $dateLabel((string)$r['from']) . ($r['to'] && $r['to'] !== $r['from'] ? ' – ' . $dateLabel((string)$r['to']) : '');
              ?>
              <article class="leave-request">
                <div class="request-head"><h3><?= $isLeave ? 'Nghỉ phép năm' : 'Bổ sung chấm công' ?><?= $isAdmin ? ' · ' . $h($person($r['emp'])) : '' ?></h3>
                  <span class="leave-tag <?= $h($r['status']) ?>"><?= $h($statuses[$r['status']] ?? $r['status']) ?></span>
                </div>
                <?php $window = $isLeave ? '' : $shiftLabel((string)($r['start_at'] ?? ''), (string)($r['end_at'] ?? '')); ?>
                <p class="request-meta"><?= $h($window !== '' ? $window : $range) ?>
                  <?php if ($isLeave && count($r['days']) > 0): ?> · <?= count($r['days']) ?> ngày công<?php endif; ?>
                </p>
                <?php if (!$isLeave): ?>
                  <?php
                  $beforeIn = (string)($r['before_in'] ?? '');
                  $beforeOut = (string)($r['before_out'] ?? '');
                  $afterIn = (string)(($r['time_in'] ?? '') ?: $beforeIn);
                  $afterOut = (string)(($r['time_out'] ?? '') ?: $beforeOut);
                  ?>
                  <dl class="review-comparison">
                    <div><dt>Trước</dt><dd>Vào <?= $h($beforeIn ?: '—') ?> · Ra <?= $h($beforeOut ?: '—') ?></dd></div>
                    <div><dt>Đề xuất</dt><dd>Vào <?= $h($afterIn ?: '—') ?> · Ra <?= $h($afterOut ?: '—') ?></dd></div>
                  </dl>
                <?php endif; ?>
                <p class="request-reason"><?= $h($r['reason']) ?></p>
                <?php if (!empty($r['note'])): ?><p class="leave-hint"><strong>Phản hồi:</strong> <?= $h($r['note']) ?></p><?php endif; ?>
                <?php if (!empty($r['decision_by']) || !empty($r['decision_at'])): ?>
                  <p class="leave-hint decision"><strong>Xử lý:</strong>
                    <?= $h($r['decision_by'] ?? '') ?>
                    <?php if (!empty($r['decision_at'])):
                    $decisionAt = str_replace('T',' ',(string)$r['decision_at']); ?>
                      · <?= $h($dateLabel(substr($decisionAt, 0, 10)) . ' ' . substr($decisionAt, 11, 5)) ?>
                    <?php endif; ?>
                  </p>
                <?php endif; ?>
                <?php if ($r['status'] === 'pending'): ?>
                  <?php if ($isAdmin): ?>
                    <form method="post" action="<?= $h($current) ?>" class="leave-review">
                      <?php $hidden('decide'); ?><input type="hidden" name="id" value="<?= $h($r['id']) ?>">
                      <label>Phản hồi <input type="text" name="note" maxlength="300" placeholder="Bắt buộc nếu từ chối"></label>
                      <div class="button-row">
                        <button class="button button--primary" name="decision" value="approved">Duyệt</button>
                        <button class="button button--danger" name="decision" value="rejected">Từ chối</button>
                      </div>
                    </form>
                  <?php else: ?>
                    <form method="post" action="<?= $h($current) ?>" class="leave-inline" data-confirm="Hủy yêu cầu đang chờ duyệt?">
                      <?php $hidden('request_cancel'); ?><input type="hidden" name="id" value="<?= $h($r['id']) ?>">
                      <button type="submit" class="button button--secondary">Hủy yêu cầu</button>
                    </form>
                  <?php endif; ?>
                <?php endif; ?>
              </article>
              <?php endforeach; ?>
            </div>
            <?php endif; ?>
          </section>

        <?php endif; ?>
      <?php endif; ?>
    </section>
</main>
<script src="/public/js/leave.js?v=<?= $assetVersion('public/js/leave.js') ?>" defer></script>
<?php require __DIR__ . '/../layouts/footer.php'; ?>
