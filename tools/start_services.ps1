param([switch]$AIOnly)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = '1'
$env:PYTHONIOENCODING = 'utf-8'
$projectRoot = Split-Path $PSScriptRoot -Parent
$aiRoot = Join-Path $projectRoot 'pbl4-face-ai'
$webRoot = Join-Path $projectRoot 'DoAn_ChamCong_AI'

# Read local runtime settings without copying .env values into source files.
$dotenvPath = Join-Path $projectRoot '.env'
if (Test-Path -LiteralPath $dotenvPath) {
    foreach ($line in Get-Content -LiteralPath $dotenvPath) {
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$') {
            $name = $Matches[1]
            $value = $Matches[2].Trim().Trim('"').Trim("'")
            if ([string]::IsNullOrEmpty([Environment]::GetEnvironmentVariable($name, 'Process'))) {
                [Environment]::SetEnvironmentVariable($name, $value, 'Process')
            }
        }
    }
}

# Tu dong nhan dien moi truong ao (.venv-pbl4 hoac .venv)
$taskPython = Join-Path $aiRoot '.venv-pbl4\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $taskPython)) {
    $taskPython = Join-Path $aiRoot '.venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $taskPython)) { throw 'Missing virtualenv (.venv or .venv-pbl4). Follow pbl4-face-ai/docs/README.md.' }

$runRoot = Join-Path $projectRoot '.pbl4-run'
New-Item -ItemType Directory -Path $runRoot -Force | Out-Null
$statePath = Join-Path $runRoot 'services.json'
$owned = @()
if (Test-Path -LiteralPath $statePath) {
    $previous = ConvertFrom-Json -InputObject (Get-Content -LiteralPath $statePath -Raw)
    $owned = @($previous)
}

# Keep PBL4 Face AI as the sole camera owner; AI1 reads frames through its HTTP relay.
$services = @(
    @{ Name='ai'; Script=(Join-Path $aiRoot 'ai_web_service.py'); Cwd=$aiRoot; Url='http://127.0.0.1:5001/health'; Service='PBL4 Face AI Service' },
    @{ Name='ai1'; Script=(Join-Path $webRoot 'ai_service.py'); Cwd=$webRoot; Url='http://127.0.0.1:5002/health'; Service='python-ai' }
)

foreach ($service in $services) {
    $healthy = $false
    try { $health = Invoke-RestMethod -Uri $service.Url -TimeoutSec 2; $healthy = $health.service -eq $service.Service } catch {}
    if ($healthy) { Write-Output "$($service.Name): already running"; continue }
    foreach ($entry in @($owned | Where-Object { $_.Name -eq $service.Name })) {
        $existing = Get-Process -Id $entry.Pid -ErrorAction SilentlyContinue
        if ($null -ne $existing) {
            throw "$($service.Name) has an unresponsive recorded PID. Run tools/stop_services.ps1 and inspect logs before restarting."
        }
    }
    $stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
    $stdout = Join-Path $runRoot "$($service.Name)-$stamp.out.log"
    $stderr = Join-Path $runRoot "$($service.Name)-$stamp.err.log"
    if ($service.Name -eq 'ai1') {
        if ([string]::IsNullOrWhiteSpace($env:PBL4_INTERNAL_TOKEN)) {
            throw 'PBL4_INTERNAL_TOKEN is missing. Set it in the repository-root .env before starting AI1.'
        }
        $env:AI1_BIND_HOST = '0.0.0.0'
        $env:AI1_SERVICE_PORT = '5002'
        $env:PHP_FACE_GALLERY_URL = 'http://127.0.0.1:8080/?action=internal_face_gallery'
        $env:FLASK_CAMERA_FRAME_URL = 'http://127.0.0.1:5001/internal/camera/frame'
    }
    $child = Start-Process -FilePath $taskPython -ArgumentList @('-B', ('"' + $service.Script + '"')) -WorkingDirectory $service.Cwd -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr -PassThru
    $owned = @($owned | Where-Object { $_.Name -ne $service.Name })
    $owned += [pscustomobject]@{ Name=$service.Name; Pid=$child.Id; Started=$child.StartTime.ToUniversalTime().ToString('o'); Python=$taskPython }
    ConvertTo-Json -InputObject @($owned) -Depth 3 | Set-Content -LiteralPath $statePath -Encoding UTF8
    $deadline = (Get-Date).AddSeconds(25)
    do {
        Start-Sleep -Milliseconds 500
        if ($child.HasExited) { throw "$($service.Name) exited. See $stderr" }
        try { $health = Invoke-RestMethod -Uri $service.Url -TimeoutSec 2; $healthy = $health.service -eq $service.Service } catch {}
    } until ($healthy -or (Get-Date) -ge $deadline)
    if (-not $healthy) { throw "$($service.Name) is not ready. See $stderr" }
    Write-Output "$($service.Name): ready at $($service.Url) (PID $($child.Id))"
}
Write-Output 'Web/DB were not restarted by this script. Web: http://localhost:8080'
