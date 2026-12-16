[CmdletBinding()]
param()
$ErrorActionPreference='Stop'
$App = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$Logs=Join-Path $App 'runtime\logs'
New-Item -ItemType Directory -Force -Path $Logs | Out-Null
$events=Join-Path $Logs 'launcher-events.jsonl'
$technical=Join-Path $Logs ('launcher-' + (Get-Date -Format 'yyyyMMdd_HHmmss') + '.log')
function Write-LauncherEvent([string]$Level,[string]$Message) {
    $stamp=[DateTimeOffset]::Now.ToString('yyyy-MM-ddTHH:mm:ss.fffzzz')
    $safe=[regex]::Replace($Message,'(?i)\b(password|token|secret|authorization)\b\s*[:=]\s*\S+','$1=[redacted]')
    $safe=[regex]::Replace($safe,'(?i)\bMaNV\b\s*[:=]\s*\S+','MaNV=[redacted]')
    $entry=[ordered]@{timestamp=$stamp;service='LAUNCHER';level=$Level;message=$safe}
    Add-Content -LiteralPath $events -Value ($entry|ConvertTo-Json -Compress) -Encoding utf8
}
try {
    Write-LauncherEvent 'INFO' 'Bắt đầu kiểm tra và khởi động PBL4.'
    $start=Join-Path $App 'scripts\start_test_clone.ps1'
    if(!(Test-Path -LiteralPath $start)){throw 'Không tìm thấy launcher dịch vụ PBL4.'}
    $output=@(& $start -ModelProfile finetuned -CameraSource webcam 2>&1)
    foreach($line in $output){$stamp=[DateTimeOffset]::Now.ToString('yyyy-MM-ddTHH:mm:ss.fffzzz');Add-Content -LiteralPath $technical -Value ($stamp+' | LAUNCHER | INFO | '+([string]$line)) -Encoding utf8}
    $alreadyStarting=@($output|ForEach-Object{[string]$_}|Where-Object{$_ -match '^CLONE_START_ALREADY_IN_PROGRESS\b'}).Count -gt 0
    if($alreadyStarting){Write-LauncherEvent 'INFO' 'Đang có một lần khởi động; bỏ qua yêu cầu trùng.';return}
    $marker=@($output|ForEach-Object{[string]$_}|Where-Object{$_ -match '^CLONE_(READY|ALREADY_RUNNING)\b'}|Select-Object -Last 1)
    if($marker.Count -eq 0){throw 'Launcher không xác nhận trạng thái sẵn sàng. Mở DEMO_LOGS.bat để xem trạng thái dịch vụ.'}
    Start-Process 'http://127.0.0.1:8081/?action=login'
} catch {
    $reason=$_.Exception.GetType().Name
    $detail=[regex]::Replace([string]$_.Exception.Message,'(?i)\b(password|token|secret|authorization)\b\s*[:=]\s*\S+','$1=[redacted]')
    $detail=[regex]::Replace($detail,'(?i)\bMaNV\b\s*[:=]\s*\S+','MaNV=[redacted]')
    $stamp=[DateTimeOffset]::Now.ToString('yyyy-MM-ddTHH:mm:ss.fffzzz')
    Add-Content -LiteralPath $technical -Value ($stamp+' | LAUNCHER | ERROR | Startup failed: ' + $reason + ' | ' + $detail) -Encoding utf8
    Write-LauncherEvent 'ERROR' 'Không khởi động được đầy đủ dịch vụ. Mở DEMO_LOGS.bat để xem trạng thái.'
    try {
        Add-Type -AssemblyName PresentationFramework
        [System.Windows.MessageBox]::Show('PBL4 chưa khởi động xong. Mở DEMO_LOGS.bat để xem dịch vụ nào đang lỗi.','PBL4', 'OK', 'Warning') | Out-Null
    } catch {}
}
