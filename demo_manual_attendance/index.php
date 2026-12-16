<?php
declare(strict_types=1);
const CSS = ['app.css','theme.css','pbl4-design.css'];
$route=parse_url($_SERVER['REQUEST_URI'] ?? '/',PHP_URL_PATH);
if (preg_match('~^/css/([a-z0-9.-]+)$~D',(string)$route,$asset) && in_array($asset[1],CSS,true)) {
    header('Content-Type: text/css; charset=utf-8');
    readfile(dirname(__DIR__).'/source/DoAn_ChamCong_AI_Finetuned_Test/public/css/'.$asset[1]); return;
}
if ($route!=='/') {http_response_code(404); return;}
require __DIR__.'/DemoLedger.php';
session_name('PBL4ManualAttendanceDemo');
session_start(['use_strict_mode'=>1,'cookie_httponly'=>true,'cookie_samesite'=>'Strict','cookie_path'=>'/','use_only_cookies'=>1]);
header('Cache-Control: no-store');
header('Content-Type: text/html; charset=utf-8');
header("Content-Security-Policy: default-src 'self'; style-src 'self' 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'");
header('X-Content-Type-Options: nosniff');
$_SESSION['token'] ??= bin2hex(random_bytes(32));
$_SESSION['events'] ??= [];
$demo=new DemoLedger();
foreach ($_SESSION['events'] as $event) { $demo->apply($event); }
$message=$_SESSION['message'] ?? null;
unset($_SESSION['message']);
$error=null; $failedId=null;
if ($_SERVER['REQUEST_METHOD']==='POST') {
    if (!is_string($_POST['token'] ?? null) || !hash_equals($_SESSION['token'],$_POST['token'])) {
        http_response_code(403); $error='Phiên dùng thử không hợp lệ. Hãy tải lại trang.';
    } elseif (($_POST['mode'] ?? null)==='reset') {
        $_SESSION['events']=[]; header('Location: /',true,303); return;
    } else {
        $event=array_intersect_key($_POST,array_flip(['assignment','kind','time','reason']));
        $event['recorded_at']=(new DateTimeImmutable('now',new DateTimeZone('Asia/Ho_Chi_Minh')))->format('Y-m-d H:i:s');
        try {
            $demo->apply($event);
            $_SESSION['events'][]=$event;
            $_SESSION['message']='Đã bổ sung lượt '.($event['kind']==='in'?'vào':'ra').' và cập nhật tổng hợp công mẫu.';
            header('Location: /',true,303); return;
        } catch (DomainException $e) {
            http_response_code(422); $error=$e->getMessage();
            $failedId=filter_var($_POST['assignment'] ?? null,FILTER_VALIDATE_INT);
        }
    }
} elseif ($_SERVER['REQUEST_METHOD']!=='GET') {
    http_response_code(405); header('Allow: GET, POST'); return;
}
[$rows,$audit,$months]=$demo->read();
$h=static fn($x): string=>htmlspecialchars((string)$x,ENT_QUOTES | ENT_SUBSTITUTE,'UTF-8');
$fmt=static fn($x): string=>is_string($x)&&$x!==''?substr($x,11,5):'—';
?>
<!doctype html>
<html lang="vi">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>PBL4 · Thử bổ sung chấm công</title>
<?php foreach (CSS as $css): ?><link rel="stylesheet" href="/css/<?= $h($css) ?>"><?php endforeach; ?>
<style>
body {background:#f3f6fa;color:#172342;margin:0}
.demo-top {background:#14213c;color:white;padding:18px clamp(16px,4vw,48px); display:flex;align-items:center;justify-content:space-between;gap:16px; flex-wrap:wrap}
.demo-top strong {font-size:18px}
.demo-wrap {max-width:1180px;margin:auto;padding:28px clamp(12px,4vw,46px) 48px}
.demo-wrap h1 {font-size:clamp(24px,4vw,34px);margin:0 0 7px}
.demo-wrap h2 {font-size:19px; margin:0}
.demo-head {display:flex;align-items:flex-end;justify-content:space-between;gap:12px; flex-wrap:wrap;margin-bottom:20px}
.demo-head p {margin:0;color:#4d5c73}
.demo-panel {background:white;border:1px solid #d7e1ee;border-radius:13px;margin-bottom:18px;overflow:hidden}
.demo-bar {padding:12px 16px;border-bottom:1px solid #e5ebf2}
.demo-table {width:100%; border-collapse:collapse;text-align:left}
.demo-table th,.demo-table td {padding:14px 12px;border-bottom:1px solid #e5ebf2;vertical-align:top}
.demo-table th{background:#f3f6fa}
.demo-table tr:last-child td{border-bottom:0}
.demo-form textarea {min-height:75px;resize:vertical}
.demo-form {display:grid;gap:10px;margin-top:10px}
.demo-form label {font-weight:600;display:grid;gap:5px}
.demo-form input,.demo-form textarea {width:100%;min-width:0}
.demo-summary {display:flex;flex-wrap:wrap;gap:18px;padding:14px 16px}
.demo-summary span {font-variant-numeric:tabular-nums}
.demo-pill {display:inline-block;color:#80340f;background:#fdf0e6;border:1px solid #f2cdb5;font-size:13px;padding:3px 8px;border-radius:20px}
.demo-action summary{display:inline-flex;cursor:pointer;white-space:normal;text-align:left}
.demo-action summary::marker {content:''}
.demo-log {margin:4px 0 0;color:#4d5c73;max-width:23ch;overflow-wrap:anywhere}
@media(max-width:670px) {
.demo-table,.demo-table tbody,.demo-table tr,.demo-table td {display:block;width:auto}
.demo-table thead {position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
.demo-table tr {padding:10px 12px;border-bottom:1px solid #d7e1ee}
.demo-table td {border:0;padding:5px 4px}
.demo-table td::before {content:attr(data-label) ": ";font-weight:600}
.demo-table td:last-child::before {content:none}
.demo-log {max-width:none}
}
</style>
</head>
<body class="admin-page">
<header class="demo-top"><strong>Chấm công AI</strong><span class="demo-pill">Bản thử · Chỉ dùng dữ liệu mẫu</span></header>
<main class="demo-wrap">
  <div class="demo-head">
    <div><h1>Chấm công</h1><p>Thử bổ sung lượt vào hoặc ra còn thiếu. Không kết nối cơ sở dữ liệu thật.</p></div>
    <form method="post"><input type="hidden" name="token" value="<?= $h($_SESSION['token']) ?>"><button class="button button--secondary" name="mode" value="reset">Đặt lại mẫu</button></form>
  </div>
  <?php if ($message!==null): ?><div class="notice notice--success" role="status"><?= $h($message) ?></div><?php endif ?>
  <?php if ($error!==null): ?><div class="notice notice--error" role="alert"><?= $h($error) ?></div><?php endif ?>
  <section class="demo-panel" aria-labelledby="demo-table-title">
    <div class="demo-bar"><h2 id="demo-table-title">Bảng chấm công</h2></div>
    <table class="demo-table"><thead><tr><th>Ngày</th><th>Nhân viên</th><th>Ca làm việc</th><th>Giờ vào</th><th>Giờ ra</th><th>Thao tác</th></tr></thead>
    <tbody>
    <?php foreach ($rows as $row):
      $id=(int)$row['MaNV']-900; $kind=$row['GioVao']===null?'in':($row['GioRa']===null?'out':null);
      $label=$kind==='in'?'Giờ vào':'Giờ ra';
      $oldInput=$failedId===$id;
    ?>
    <tr>
      <td data-label="Ngày"><?= $h((new DateTimeImmutable($row['Ngay']))->format('d/m/Y')) ?></td>
      <td data-label="Nhân viên"><strong><?= $h($row['HoTen']) ?></strong></td>
      <td data-label="Ca làm việc"><?= $h($row['TenCa']) ?><br>08:00–17:00</td>
      <?php foreach (['in'=>['GioVao','Giờ vào'],'out'=>['GioRa','Giờ ra']] as $key=>[$field,$name]): $change=$audit[$id][$key] ?? null; ?>
      <td data-label="<?= $h($name) ?>"><?= $h($fmt($row[$field])) ?>
        <?php if ($change!==null): ?><br><span class="demo-pill">Thủ công</span>
         <p class="demo-log"><strong><?= $h($change['NguoiGhi']) ?></strong><br><?= $h((new DateTimeImmutable($change['GhiLuc']))->format('d/m/Y H:i')) ?><br><?= $h($change['LyDo']) ?></p>
        <?php endif ?>
      </td>
      <?php endforeach ?>
      <td>
      <?php if ($kind===null): ?>Hoàn thành<?php else: ?>
        <details class="demo-action" <?= $oldInput?'open':'' ?>><summary class="button button--secondary">Bổ sung chấm công</summary>
        <form class="demo-form" method="post">
          <input type="hidden" name="token" value="<?= $h($_SESSION['token']) ?>">
          <input type="hidden" name="assignment" value="<?= $id ?>">
          <input type="hidden" name="kind" value="<?= $h($kind) ?>">
          <label><?= $h($label) ?> thực tế <input name="time" type="datetime-local" min="<?= $h($row['Ngay'].'T00:00') ?>" max="<?= $h($row['Ngay'].'T23:59') ?>" value="<?= $h($oldInput&&is_string($_POST['time']??null)?$_POST['time']:substr(str_replace(' ','T',$row[$kind==='in'?'DuKienVao':'DuKienRa']),0,16)) ?>" required></label>
          <label>Lý do <textarea name="reason" minlength="3" maxlength="240" required placeholder="Ví dụ: camera không nhận diện"><?= $h($oldInput&&is_string($_POST['reason']??null)?$_POST['reason']:'') ?></textarea></label>
          <button class="button button--primary" type="submit">Lưu lượt <?= $kind==='in'?'vào':'ra' ?></button>
        </form></details>
      <?php endif ?>
      </td>
    </tr>
    <?php endforeach ?>
    </tbody></table>
  </section>
  <section class="demo-panel" aria-labelledby="demo-summary-title">
    <div class="demo-bar"><h2 id="demo-summary-title">Tổng hợp công tháng · Dữ liệu mẫu</h2></div>
    <?php foreach ($months as $month=>$totals): ?>
    <div class="demo-summary"><strong><?= $h($month) ?></strong><span>Ngày công: <strong><?= (int)$totals['work_days'] ?></strong></span><span>Tổng giờ: <strong><?= $h(MonthlyAttendanceSummary::formatDuration($totals['worked_seconds'])) ?></strong></span><span>Vắng ca: <strong><?= (int)$totals['absent'] ?></strong></span></div>
    <?php endforeach ?>
  </section>
</main>
</body></html>
