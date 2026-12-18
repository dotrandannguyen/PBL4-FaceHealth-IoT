[CmdletBinding()]
param([switch]$ValidateOnly)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$StatePath=Join-Path $Root 'runtime\clone_services.json'
if(!(Test-Path $StatePath)){Write-Output 'No clone service manifest; nothing stopped.';exit 0}
$state=Get-Content -LiteralPath $StatePath -Raw|ConvertFrom-Json
if((Resolve-Path -LiteralPath $state.Root).Path -ne $Root -or $state.Database -ne 'doan_chamcong_ai_finetuned_test' -or [int]$state.DatabasePort -ne 3306){throw 'Clone runtime manifest identity mismatch; refusing to stop services.'}
$validated=@()
foreach($item in $state.Processes){$p=Get-Process -Id ([int]$item.Id) -ErrorAction SilentlyContinue;if(!$p){continue};$info=Get-CimInstance Win32_Process -Filter "ProcessId=$([int]$item.Id)";if(!$info){throw "Cannot inspect PID $($item.Id)."};$cmd=[string]$info.CommandLine
if($p.Path -ne [string]$item.Path -or -not $cmd.Contains([string]$item.Script)){throw "PID $($item.Id) no longer matches recorded clone process; refusing to stop."}
$validated+=@{Id=[int]$item.Id;Name=[string]$item.Name;Port=[int]$item.Port}}
if($ValidateOnly){$validated|ForEach-Object{Write-Output "VALIDATED $($_.Name) PID=$($_.Id) port=$($_.Port)"};Write-Output 'XAMPP MySQL was not stopped.';exit 0}
foreach($entry in $validated){
    $children=@()
    if($entry.Name -eq 'apache'){
        $apacheConfig=Join-Path $Root 'runtime\apache\pbl4-8081.conf'
        $children=@(Get-CimInstance Win32_Process -Filter "ParentProcessId=$($entry.Id) AND Name='httpd.exe'" |
            Where-Object { $_.ExecutablePath -eq 'C:\xampp\apache\bin\httpd.exe' -and
                ([string]$_.CommandLine).Contains($apacheConfig) })
    }
    Stop-Process -Id $entry.Id -ErrorAction Stop
    foreach($child in $children){
        $current=Get-CimInstance Win32_Process -Filter "ProcessId=$($child.ProcessId)" -ErrorAction SilentlyContinue
        if($current -and $current.CreationDate -eq $child.CreationDate -and $current.CommandLine -eq $child.CommandLine){
            Stop-Process -Id $child.ProcessId -ErrorAction SilentlyContinue
        }
    }
    Write-Output "STOPPED $($entry.Name) PID=$($entry.Id)"
}
Remove-Item -LiteralPath $StatePath -Force
Write-Output 'XAMPP MySQL was not stopped.'