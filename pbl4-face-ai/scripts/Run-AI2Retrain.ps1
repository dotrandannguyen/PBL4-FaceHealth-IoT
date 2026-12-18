param(
    [ValidateRange(5, 240)][int]$BudgetMinutes = 240,
    [ValidateRange(1, 12)][int]$Jobs = 4,
    [switch]$SkipDrozy
)

$ErrorActionPreference = 'Stop'
$started = [System.Diagnostics.Stopwatch]::StartNew()
Push-Location (Split-Path $PSScriptRoot -Parent)
try {
    $root = '../.pbl4-run/ai2-temporal'
    $python = Join-Path $root 'venv/Scripts/python.exe'
    $triplet = Join-Path $root 'three-snapshot'
    $output = Join-Path $root 'triplet-retrain'
    if (!(Test-Path -LiteralPath $python)) { throw "Existing CPU environment missing at $python" }

    foreach ($group in @{
        temporal = $root
        upgrade = (Join-Path $root 'upgrade')
        triplet = $triplet
        blink = '../../AI2-UTA-RLDD'
        status = 'data/backup_ai2'
    }.GetEnumerator()) {
        if (!(Test-Path -LiteralPath $group.Value)) { continue }
        $backup = Join-Path (Join-Path $root 'retrain-preserved') $group.Key
        New-Item -ItemType Directory -Path $backup -Force | Out-Null
        Get-ChildItem -LiteralPath $group.Value -File | Where-Object {
            $_.Extension -in '.pkl', '.joblib', '.csv', '.json', '.npy', '.npz', '.sqlite', '.sqlite3', '.py'
        } | ForEach-Object {
            $copy = Join-Path $backup $_.Name
            if (!(Test-Path -LiteralPath $copy)) { Copy-Item -LiteralPath $_.FullName -Destination $copy }
        }
    }

    if (!(Test-Path -LiteralPath (Join-Path $triplet 'features.csv'))) {
        & $python -B -u -m src.ai2_triplet_train --workers $([Math]::Min($Jobs, 6))
        if ($LASTEXITCODE -ne 0) { throw 'Could not recover the UTA-RLDD feature cache.' }
    }
    $remaining = [int][Math]::Floor($BudgetMinutes - $started.Elapsed.TotalMinutes)
    if ($remaining -le 1) { throw 'Time budget expired while preparing the cache.' }
    & $python -B -u -m src.ai2_retrain --jobs $Jobs --budget-minutes ($remaining - 1)
    if ($LASTEXITCODE -ne 0) { throw 'Training stopped. Rerun to resume the saved trials.' }

    if (!(Test-Path -LiteralPath (Join-Path $output 'replay.json')) -and $started.Elapsed.TotalMinutes -lt $BudgetMinutes) {
        & $python -B -u -m src.ai2_replay
        if ($LASTEXITCODE -ne 0) { Write-Warning 'Replay failed. The model and evaluation are available.' }
    }
    $remaining = [int][Math]::Floor($BudgetMinutes - $started.Elapsed.TotalMinutes)
    if (!$SkipDrozy -and $remaining -gt 5) {
        & $python -B -u -m src.ai2_drozy --download --budget-minutes ($remaining - 5)
        if ($LASTEXITCODE -eq 0) {
            $remaining = [int][Math]::Floor($BudgetMinutes - $started.Elapsed.TotalMinutes)
            if ($remaining -gt 0) {
                & $python -B -u -m src.ai2_drozy_eval --budget-minutes $remaining
                if ($LASTEXITCODE -ne 0) { Write-Warning 'DROZY evaluation stopped. Rerun to resume.' }
            }
        } else { Write-Warning 'DROZY download stopped. The UTA-RLDD report is available.' }
    }
    Write-Host "AI2 experiment outputs saved in $output"
} finally {
    Pop-Location
}
