[CmdletBinding()]
param([switch]$Once)
$ErrorActionPreference = 'SilentlyContinue'
$App = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$Runtime = Join-Path $App 'runtime'
$Logs = Join-Path $Runtime 'logs'
$ManifestPath = Join-Path $App 'models\model_profiles.json'
$ExpectedHash = ''
$ExpectedThreshold = [double]::NaN
try {
    $profile = (Get-Content -LiteralPath $ManifestPath -Encoding UTF8 -Raw | ConvertFrom-Json).profiles.finetuned
    $ExpectedHash = [string]$profile.sha256
    $ExpectedThreshold = [double]::Parse([string]$profile.threshold_reference,[Globalization.CultureInfo]::InvariantCulture)
} catch {}
$mutex = [System.Threading.Mutex]::new($false, 'Local\PBL4_Demo_Log_Monitor')
$ownsMutex = $false
try { $ownsMutex = $mutex.WaitOne(0) } catch [System.Threading.AbandonedMutexException] { $ownsMutex = $true }
if (-not $ownsMutex) { exit 0 }

$script:NetstatSnapshot = @()
$script:NetstatSnapshotAt = [DateTime]::MinValue
$script:LastServiceRefresh = [DateTime]::MinValue
function Get-Listener([int]$Port) {
    if (((Get-Date) - $script:NetstatSnapshotAt).TotalSeconds -ge 1.5) {
        $netstatExe = Join-Path $env:SystemRoot 'System32\netstat.exe'
        $script:NetstatSnapshot = if (Test-Path -LiteralPath $netstatExe) { @(& $netstatExe -ano -p tcp 2>$null) } else { @() }
        $script:NetstatSnapshotAt = Get-Date
    }
    $pattern = '^\s*TCP\s+.*:' + $Port + '\s+\S+\s+LISTENING\s+(\d+)\s*$'
    foreach ($line in $script:NetstatSnapshot) {
        if ([string]$line -match $pattern) {
            return [pscustomobject]@{ LocalPort=$Port; OwningProcess=[int]$Matches[1] }
        }
    }
    return $null
}
function Test-Http([string]$Url) {
    try {
        $response = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 2
        return ($response.StatusCode -ge 200 -and $response.StatusCode -lt 400)
    } catch {
        return $false
    }
}
function Get-ServiceRows {
    $rows = [System.Collections.Generic.List[object]]::new()
    $web = Get-Listener 8081
    $webText = if ($web -and (Test-Http 'http://127.0.0.1:8081/?action=login')) { 'SẴN SÀNG · Web' } elseif ($web) { 'CỔNG MỞ · Web chưa xác minh' } else { 'ĐANG TẮT · Web' }
    $rows.Add([pscustomobject]@{Name='WEB'; Port=8081; Text=$webText; Color=if($webText.StartsWith('SẴN')){'Green'}else{'DarkGray'}})

    $aiListener = Get-Listener 5101
    $aiText = 'ĐANG TẮT · AI Fine-tuned'
    $aiColor = 'DarkGray'
    if ($aiListener) {
        try {
            $health = Invoke-RestMethod -Uri 'http://127.0.0.1:5101/health' -TimeoutSec 3
            if ($health.model_ready -and $health.model_sha256 -eq $ExpectedHash -and [int]$health.embedding_dimensions -eq 512 -and $health.operating_mode -eq 'PREVIEW_ONLY') {
                $aiText = 'SẴN SÀNG · AI Fine-tuned · PREVIEW_ONLY'
                $aiColor = 'Green'
            } else {
                $aiText = 'ĐANG CHẠY · AI cần kiểm tra cấu hình'
                $aiColor = 'Yellow'
            }
        } catch {
            $aiText = 'CỔNG MỞ · AI chưa trả health'
            $aiColor = 'Yellow'
        }
    }
    $rows.Add([pscustomobject]@{Name='AI1'; Port=5101; Text=$aiText; Color=$aiColor})

    $cameraListener = Get-Listener 5100
    $cameraText = 'ĐANG TẮT · Camera Relay'
    $cameraColor = 'DarkGray'
    if ($cameraListener) {
        try {
            $camera = Invoke-RestMethod -Uri 'http://127.0.0.1:5100/health' -TimeoutSec 2
            if ($camera.service -eq 'clone-camera-relay') {
                $cameraText = if ($camera.camera_opened) { 'SẴN SÀNG · Camera Relay · đang có nguồn' } else { 'SẴN SÀNG · Camera Relay · camera chờ preview' }
                $cameraColor = 'Green'
            } else {
                $cameraText = 'CỔNG MỞ · Camera chưa xác minh'
                $cameraColor = 'Yellow'
            }
        } catch {
            $cameraText = 'CỔNG MỞ · Camera chưa trả health'
            $cameraColor = 'Yellow'
        }
    }
    $rows.Add([pscustomobject]@{Name='CAMERA'; Port=5100; Text=$cameraText; Color=$cameraColor})

    $dbListener = Get-Listener 3306
    $dbText = 'ĐANG TẮT · MySQL XAMPP'
    $dbColor = 'DarkGray'
    if ($dbListener) {
        $process = Get-Process -Id $dbListener.OwningProcess -ErrorAction SilentlyContinue
        if ($process -and $process.Path -and [IO.Path]::GetFullPath($process.Path) -ieq 'C:\xampp\mysql\bin\mysqld.exe') {
            $dbText = 'SẴN SÀNG · MySQL XAMPP'
            $dbColor = 'Green'
        } else {
            $dbText = 'CỔNG MỞ · tiến trình chưa xác minh'
            $dbColor = 'Yellow'
        }
    }
    $rows.Add([pscustomobject]@{Name='DATABASE'; Port=3306; Text=$dbText; Color=$dbColor})

    $iot = Get-Listener 8082
    $iotText = if ($iot) { 'ĐANG CHẠY · API thiết bị' } else { 'TẮT · API thiết bị tùy chọn' }
    $rows.Add([pscustomobject]@{Name='IOT'; Port=8082; Text=$iotText; Color=if($iot){'Green'}else{'DarkGray'}})
    return $rows
}
function Protect-EventMessage([string]$Message) {
    $safe = [regex]::Replace($Message, '(?i)\b(password|token|secret|authorization)\b\s*[:=]\s*\S+', '$1=[ẩn]')
    $safe = [regex]::Replace($safe, '(?i)\bMaNV\b\s*[:=]\s*\S+', 'MaNV=[ẩn]')
    $safe = [regex]::Replace($safe, '\bNV\d{2,}\b', '[nhân viên]', 'IgnoreCase')
    $safe = [regex]::Replace($safe, '\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b', '[email]', 'IgnoreCase')
    return $safe
}
function Read-RecentEvents {
    if (-not (Test-Path -LiteralPath $Logs)) { return @() }
    $items = foreach ($file in Get-ChildItem -LiteralPath $Logs -Filter '*-events.jsonl*' -File -ErrorAction SilentlyContinue) {
        Get-Content -LiteralPath $file.FullName -Encoding UTF8 -Tail 80 -ErrorAction SilentlyContinue | ForEach-Object {
            try { $_ | ConvertFrom-Json } catch {}
        }
    }
    return @($items | Where-Object { $_.timestamp -and $_.service -and $_.level } | Sort-Object timestamp | Select-Object -Last 12)
}

try {
    $Host.UI.RawUI.WindowTitle = 'PBL4 | Nhật ký hoạt động'
    Write-Host 'PBL4 · THEO DÕI HOẠT ĐỘNG' -ForegroundColor Cyan
    Write-Host 'Chỉ theo dõi tiến trình hiện có; màn hình này không khởi động dịch vụ hay mở camera.' -ForegroundColor DarkGray
    Write-Host 'Nhấn Q để đóng.' -ForegroundColor DarkGray
    Write-Host ''
    $initialRows = @(Get-ServiceRows)
    if ($Once) {
        foreach ($row in $initialRows) { Write-Host ('{0,-8} {1,-5} {2}' -f $row.Name,$row.Port,$row.Text) -ForegroundColor $row.Color }
        Write-Host ''
        Write-Host 'SỰ KIỆN GẦN ĐÂY' -ForegroundColor Cyan
        $onceEvents = @(Read-RecentEvents)
        foreach ($entry in $onceEvents) {
            $color = if ($entry.level -eq 'ERROR') {'Red'} elseif ($entry.level -eq 'WARN') {'Yellow'} else {'Gray'}
            Write-Host ('{0} | {1,-8} | {2,-5} | {3}' -f $entry.timestamp,$entry.service,$entry.level,(Protect-EventMessage ([string]$entry.message))) -ForegroundColor $color
        }
        if ($onceEvents.Count -eq 0) { Write-Host 'Chưa có sự kiện vận hành mới.' -ForegroundColor DarkGray }
        exit 0
    }
    $statusStart = [Console]::CursorTop
    foreach ($row in $initialRows) { Write-Host ('{0,-8} {1,-5} {2}' -f $row.Name,$row.Port,$row.Text) -ForegroundColor $row.Color }
    Write-Host ''
    Write-Host 'SỰ KIỆN GẦN ĐÂY' -ForegroundColor Cyan
    $seen = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $initialEvents = @(Read-RecentEvents)
    foreach ($entry in $initialEvents) {
        $key = '{0}|{1}|{2}|{3}' -f $entry.timestamp,$entry.service,$entry.level,$entry.message
        [void]$seen.Add($key)
        $color = if ($entry.level -eq 'ERROR') {'Red'} elseif ($entry.level -eq 'WARN') {'Yellow'} else {'Gray'}
        Write-Host ('{0} | {1,-8} | {2,-5} | {3}' -f $entry.timestamp,$entry.service,$entry.level,(Protect-EventMessage ([string]$entry.message))) -ForegroundColor $color
    }
    if ($initialEvents.Count -eq 0) { Write-Host 'Chưa có sự kiện vận hành mới.' -ForegroundColor DarkGray }
    $script:LastServiceRefresh = Get-Date
    while ($true) {
        if (((Get-Date) - $script:LastServiceRefresh).TotalSeconds -ge 10) {
            $rows = @(Get-ServiceRows)
            for ($i=0; $i -lt $rows.Count; $i++) {
                [Console]::SetCursorPosition(0,$statusStart+$i)
                $line = '{0,-8} {1,-5} {2}' -f $rows[$i].Name,$rows[$i].Port,$rows[$i].Text
                $width = [Math]::Max(40,[Console]::BufferWidth-1)
                [Console]::Write($line.PadRight($width))
            }
            $script:LastServiceRefresh = Get-Date
        }
        $events = @(Read-RecentEvents)
        foreach ($entry in $events) {
            $key = '{0}|{1}|{2}|{3}' -f $entry.timestamp,$entry.service,$entry.level,$entry.message
            if (-not $seen.Add($key)) { continue }
            [Console]::SetCursorPosition(0,[Console]::CursorTop)
            $color = if ($entry.level -eq 'ERROR') {'Red'} elseif ($entry.level -eq 'WARN') {'Yellow'} else {'Gray'}
            Write-Host ('{0} | {1,-8} | {2,-5} | {3}' -f $entry.timestamp,$entry.service,$entry.level,(Protect-EventMessage ([string]$entry.message))) -ForegroundColor $color
        }
        if ([Console]::KeyAvailable -and [Console]::ReadKey($true).Key -eq 'Q') { break }
        Start-Sleep -Seconds 2
    }
} finally {
    if ($ownsMutex) { try { $mutex.ReleaseMutex() } catch {} }
    $mutex.Dispose()
}
