[CmdletBinding()]
param(
    [ValidateSet('finetuned','original')][string]$ModelProfile='finetuned',
    [ValidateSet('webcam','esp32')][string]$CameraSource='webcam',
    [string]$Esp32StreamUrl='http://esp32cam.local:81/stream',
    [switch]$EnableIoTDeviceApi,
    [switch]$NativePythonConsoles
)
$ErrorActionPreference='Stop'
$startupMutex=[System.Threading.Mutex]::new($false,'Local\PBL4_Finetuned_Startup')
$startupMutexAcquired=$false
try{$startupMutexAcquired=$startupMutex.WaitOne(0)}catch [System.Threading.AbandonedMutexException]{$startupMutexAcquired=$true}
if(!$startupMutexAcquired){Write-Output 'CLONE_START_ALREADY_IN_PROGRESS';$startupMutex.Dispose();return}
try {
$Root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$env:PBL4_ROOT=$Root
Set-Location -LiteralPath $Root
$EnvFile=Join-Path $Root '.env'
$Runtime=Join-Path $Root 'runtime'
$Logs=Join-Path $Runtime 'logs'
$Manifest=Join-Path $Root 'models\model_profiles.json'
$Python=Join-Path $Root '.venv\Scripts\python.exe'
$Php='C:\xampp\php\php.exe'
if(!(Test-Path $EnvFile) -or !(Test-Path $Manifest) -or !(Test-Path $Python) -or !(Test-Path $Php)){throw 'Clone, Python, XAMPP PHP, or model configuration is missing.'}
foreach($line in [IO.File]::ReadAllLines($EnvFile)){$text=$line.Trim();if(!$text -or $text.StartsWith('#')){continue};$i=$text.IndexOf('=');if($i -lt 1){continue};$name=$text.Substring(0,$i).Trim();$value=$text.Substring($i+1).Trim();if($name -match '^[A-Za-z_][A-Za-z0-9_]*$'){[Environment]::SetEnvironmentVariable($name,$value,'Process')}}
$env:AI1_CAMERA_SOURCE=$CameraSource
if($CameraSource -eq 'esp32'){
    try{$stream=[Uri]$Esp32StreamUrl}catch{throw 'ESP32 stream URL is not valid.'}
    if($stream.Scheme -ne 'http' -or $stream.UserInfo -or $stream.Port -ne 81 -or $stream.AbsolutePath -ne '/stream' -or $stream.Host -match 'cloudflare|trycloudflare|tunnel') {throw 'ESP32 stream must be a credential-free local HTTP /stream endpoint on port 81.'}
    $ip=$null
    if([Net.IPAddress]::TryParse($stream.Host,[ref]$ip)){
        $b=$ip.GetAddressBytes();$private=($b.Length -eq 4 -and ($b[0] -eq 10 -or ($b[0] -eq 172 -and $b[1] -ge 16 -and $b[1] -le 31) -or ($b[0] -eq 192 -and $b[1] -eq 168) ))
        if(!$private){throw 'ESP32 stream URL must use a private IPv4 address or a local .local hostname.'}
    } elseif(!$stream.Host.EndsWith('.local',[StringComparison]::OrdinalIgnoreCase)){throw 'ESP32 stream URL must use a private IPv4 address or a .local hostname.'}
    $env:AI1_ESP32_STREAM_URL=$stream.AbsoluteUri.TrimEnd('/')
}else{$env:AI1_ESP32_STREAM_URL=$Esp32StreamUrl}
$Target='doan_chamcong_ai_finetuned_test'
$DbExe='C:\xampp\mysql\bin\mysqld.exe'
$DbConfig='C:\xampp\mysql\bin\my.ini'
$DbData='C:\xampp\mysql\data'
if(!(Test-Path $DbExe) -or !(Test-Path $DbConfig) -or !(Test-Path (Join-Path $DbData 'mysql'))){throw 'XAMPP MySQL installation or data directory is missing.'}
$iniText=[IO.File]::ReadAllText($DbConfig)
if($iniText -notmatch '(?im)^\s*port\s*=\s*3306\s*$' -or $iniText -notmatch '(?im)^\s*datadir\s*=\s*"?C:/xampp/mysql/data"?\s*$'){throw 'XAMPP MySQL config does not point to the expected port 3306 and data directory.'}
New-Item -ItemType Directory -Force -Path $Logs|Out-Null
$RunId=Get-Date -Format 'yyyyMMdd_HHmmss_fff'
function Write-Pbl4Event([string]$Service,[string]$Level,[string]$Message){
    $entry=[ordered]@{timestamp=[DateTimeOffset]::Now.ToString('yyyy-MM-ddTHH:mm:ss.fffzzz');service=$Service;level=$Level;message=$Message}
    $path=Join-Path $Logs ($Service.ToLowerInvariant()+'-events.jsonl')
    [IO.File]::AppendAllText($path,(($entry|ConvertTo-Json -Compress)+[Environment]::NewLine),(New-Object System.Text.UTF8Encoding($false)))
}
function Get-Pbl4Listener([int]$Port){
    $netstatExe=Join-Path $env:SystemRoot 'System32\netstat.exe'
    if(!(Test-Path -LiteralPath $netstatExe)){throw 'Windows netstat.exe is unavailable.'}
    $pattern='^\s*TCP\s+.*:'+$Port+'\s+\S+\s+LISTENING\s+(\d+)\s*$'
    foreach($line in (& $netstatExe -ano -p tcp 2>$null)){
        if(([string]$line) -match $pattern){return [pscustomobject]@{LocalPort=$Port;OwningProcess=[int]$Matches[1]}}
    }
    return @()
}
function Get-Pbl4ProcessRecord([int]$Port,[string]$Name,[string]$Script){
    $listener=@(Get-Pbl4Listener -Port $Port)
    if($listener.Count -ne 1){throw "Expected one listening process on port $Port."}
    $process=Get-Process -Id $listener[0].OwningProcess -ErrorAction Stop
    $started=''
    try{$started=$process.StartTime.ToString('o')}catch{}
    return [ordered]@{Name=$Name;Id=$process.Id;Port=$Port;Path=[string]$process.Path;Script=$Script;Started=$started}
}
function Save-Pbl4RuntimeState([array]$ProcessRecords,[string]$AiMode,[bool]$AiAttendanceReady){
    New-Item -ItemType Directory -Force -Path $Runtime|Out-Null
    $deviceTokenConfigured=-not [string]::IsNullOrWhiteSpace($env:DEVICE_API_TOKEN) -and $env:DEVICE_API_TOKEN.Length -ge 32
    $state=[pscustomobject]@{Root=$Root;Database=$Target;DatabaseHost='127.0.0.1';DatabasePort=3306;ModelProfile=$ModelProfile;ModelSha256=$hash;Threshold=$threshold;AppDbWritesEnabled=($env:APP_DB_WRITES_ENABLED -eq '1');KioskAutoPilotEnabled=($env:KIOSK_AUTO_PILOT_ENABLED -eq '1');LegacyEmployeeIdAttendanceApiEnabled=$false;DeviceApiTokenConfigured=$deviceTokenConfigured;Ai1OperatingMode=$AiMode;Ai1AttendanceReady=$AiAttendanceReady;Processes=$ProcessRecords;StartedAt=(Get-Date).ToString('o')}
    $state|ConvertTo-Json -Depth 5|Set-Content -LiteralPath (Join-Path $Runtime 'clone_services.json') -Encoding utf8
}
$dbListener=@(Get-Pbl4Listener -Port 3306)
if(!$dbListener){
    $mysqlOut=Join-Path $Logs "mysql-$RunId.stdout.log"
    $mysqlErr=Join-Path $Logs "mysql-$RunId.stderr.log"
    $mysql=Start-Process -FilePath $DbExe -ArgumentList @("--defaults-file=$DbConfig",'--standalone') -WorkingDirectory 'C:\xampp' -WindowStyle Hidden -PassThru -RedirectStandardOutput $mysqlOut -RedirectStandardError $mysqlErr
    for($i=0;$i -lt 60;$i++){
        Start-Sleep -Seconds 1
        $dbListener=@(Get-Pbl4Listener -Port 3306)
        if($dbListener){break}
        if($mysql.HasExited){break}
    }
    if(!$dbListener){throw 'XAMPP MySQL did not start on port 3306; inspect its XAMPP error log and the private launcher log.'}
}
foreach($entry in $dbListener){
    $owner=Get-Process -Id $entry.OwningProcess -ErrorAction SilentlyContinue
    if(!$owner -or !$owner.Path -or [IO.Path]::GetFullPath($owner.Path) -ne [IO.Path]::GetFullPath($DbExe)){throw 'Port 3306 belongs to an unverified process; refusing to stop or use it.'}
}
Write-Pbl4Event 'DATABASE' 'INFO' 'MySQL XAMPP đã được xác minh trên cổng 3306.'
if($env:MARIADB_HOST -ne '127.0.0.1' -or $env:MARIADB_PORT -ne '3306' -or $env:MARIADB_DATABASE -ne $Target -or $env:MARIADB_USER -ne 'pbl4_finetuned_app' -or [string]::IsNullOrWhiteSpace($env:MARIADB_PASSWORD)){throw 'Clone DB boundary must point to the XAMPP MySQL server on 127.0.0.1:3306, the exact clone schema, and its scoped app account.'}
if($env:APP_DB_WRITES_ENABLED -ne '1'){throw 'Persistent local configuration must enable CRUD.'}
if($EnableIoTDeviceApi -and ([string]::IsNullOrWhiteSpace($env:DEVICE_API_TOKEN) -or $env:DEVICE_API_TOKEN.Length -lt 64)){throw 'A device API token of at least 64 characters is required when IoT is explicitly enabled.'}
$profiles=Get-Content -LiteralPath $Manifest -Raw|ConvertFrom-Json;$profile=$profiles.profiles.$ModelProfile;if(!$profile){throw 'Requested model profile is not configured.'};$model=Join-Path $Root $profile.recognition_onnx;if(!(Test-Path $model)){throw 'Model ONNX is missing.'};$sha256=[Security.Cryptography.SHA256]::Create();$modelStream=[IO.File]::OpenRead($model);try{$hash=[BitConverter]::ToString($sha256.ComputeHash($modelStream)).Replace('-','').ToLowerInvariant()}finally{$modelStream.Dispose();$sha256.Dispose()};if($hash -ne ([string]$profile.sha256).ToLowerInvariant()){throw 'ONNX SHA-256 does not match model profile.'};if($ModelProfile -eq 'finetuned' -and $hash -ne '38bcf8038914effe0b6172012d5d76dbf183c5c5025edac0ee7656cdec1e1373'){throw 'Fine-tuned ONNX hash does not match the handed-off file.'}
$thresholdProperty=$profile.PSObject.Properties['threshold_reference'];if(!$thresholdProperty -or $null -eq $thresholdProperty.Value){throw 'Model profile threshold_reference is missing.'};$threshold=[double]::Parse([string]$thresholdProperty.Value,[Globalization.CultureInfo]::InvariantCulture);if([double]::IsNaN($threshold)-or[double]::IsInfinity($threshold)-or$threshold-lt-1-or$threshold-gt 1){throw 'Model profile threshold_reference is outside [-1, 1].'}
$env:FACE_MODEL=$ModelProfile;$env:FACE_RECOGNITION_THRESHOLD=$threshold.ToString('R',[Globalization.CultureInfo]::InvariantCulture);$env:FACE_EMBEDDING_NAMESPACE=if($ModelProfile -eq 'finetuned'){'finetuned'}else{'original'};$env:KIOSK_ADMIN_CONFIRM_WRITES_ENABLED='0';$env:CAMERA_SERVICE_PORT='5100';$env:AI1_PORT='5101';$env:AI1_BASE_URL='http://127.0.0.1:5101';$env:AI1_SERVICE_URL='http://127.0.0.1:5101';$env:PHP_FACE_GALLERY_URL='http://127.0.0.1:8081/?action=internal_face_gallery';$env:FLASK_CAMERA_FRAME_URL='http://127.0.0.1:5100/internal/camera/frame';$env:CAMERA_FRAME_URL=$env:FLASK_CAMERA_FRAME_URL;$env:KIOSK_TOUCH_TO_WAKE=if($EnableIoTDeviceApi){'1'}else{'0'}
New-Item -ItemType Directory -Force -Path $Runtime | Out-Null
$probeFile=Join-Path $Runtime ('startup_db_probe_'+[Guid]::NewGuid().ToString('N')+'.php')
$probeSource=@'
<?php
$root = dirname(__DIR__);
require $root . '/Service/Environment.php';
ProjectEnvironment::loadFile($root . '/.env');
require $root . '/Model/Database/Database.php';
Database::assertFineTunedCloneConnection();
$pdo = Database::getConnection();
$identity = $pdo->query('SELECT DATABASE() AS db, CURRENT_USER() AS account')->fetch(PDO::FETCH_ASSOC);
if (!is_array($identity) || ($identity['db'] ?? '') !== 'doan_chamcong_ai_finetuned_test' || (!str_starts_with(strtolower((string)($identity['account'] ?? '')), 'pbl4_finetuned_app@127.0.0.1') && !str_starts_with(strtolower((string)($identity['account'] ?? '')), 'pbl4_finetuned_app@localhost'))) {
    fwrite(STDERR, "CLONE_DB_BOUNDARY_FAILED\n");
    exit(3);
}
$gallery = (int)$pdo->query("SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='FaceEmbedding_Finetuned' AND TABLE_TYPE='BASE TABLE'")->fetchColumn();
if (!Database::supportsEmployeeSoftDelete($pdo) || $gallery !== 1) {
    fwrite(STDERR, "CLONE_SCHEMA_FAILED\n");
    exit(4);
}
echo $identity['db'], "\t", $identity['account'], "\nCLONE_SCHEMA_OK\n";
'@
[IO.File]::WriteAllText($probeFile, $probeSource, (New-Object System.Text.UTF8Encoding($false)))
try {
    $probeResult = @(& $Php $probeFile 2>&1)
    $probeExit = $LASTEXITCODE
    $probeText = [string]::Join(' ', $probeResult)
    if ($probeExit -ne 0 -or -not $probeText.StartsWith($Target + [char]9) -or $probeText -notmatch 'pbl4_finetuned_app@(127\.0\.0\.1|localhost)' -or $probeText -notmatch 'CLONE_SCHEMA_OK') {
        throw "Clone DB/schema probe failed: $probeText"
    }
    Write-Output 'Verified clone database account and required schema.'
    Write-Pbl4Event 'DATABASE' 'INFO' 'Kết nối database ứng dụng đã được xác minh.'
} finally {
    if (Test-Path -LiteralPath $probeFile) { Remove-Item -LiteralPath $probeFile -Force }
}
$existingWeb=@(Get-Pbl4Listener -Port 8081)
$existingCamera=@(Get-Pbl4Listener -Port 5100)
$existingAi=@(Get-Pbl4Listener -Port 5101)
if($existingWeb -and $existingCamera -and $existingAi){
    try {
        $existingWebHealth=Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8081/?action=login' -TimeoutSec 2
        $existingAiHealth=Invoke-RestMethod 'http://127.0.0.1:5101/health' -TimeoutSec 2
        $existingCameraHealth=Invoke-RestMethod 'http://127.0.0.1:5100/health' -TimeoutSec 2
        if($existingWebHealth.StatusCode -eq 200 -and
            [string]$existingWebHealth.Headers['Server'] -like 'Apache*' -and
            $existingAiHealth.model_ready -and
            $existingAiHealth.model -eq "buffalo_l_$ModelProfile" -and
            $existingAiHealth.model_sha256 -eq $hash -and
            [int]$existingAiHealth.embedding_dimensions -eq 512 -and
            $existingAiHealth.threshold_configuration_valid -and
            [Math]::Abs([double]$existingAiHealth.threshold-$threshold) -lt 1e-12 -and
            $existingAiHealth.operating_mode -eq 'PREVIEW_ONLY' -and
            $existingAiHealth.attendance_ready -eq $false -and
            $existingCameraHealth.service -eq 'clone-camera-relay'){
            $running=@((Get-Pbl4ProcessRecord 8081 'apache' (Join-Path $Runtime 'apache\pbl4-8081.conf')),(Get-Pbl4ProcessRecord 5100 'camera-relay' 'camera_relay.py'),(Get-Pbl4ProcessRecord 5101 'ai1' 'ai_service.py'))
            if($EnableIoTDeviceApi){$running+=Get-Pbl4ProcessRecord 8082 'iot-api' 'iot_api_router.php'}
            Save-Pbl4RuntimeState $running ([string]$existingAiHealth.operating_mode) ([bool]$existingAiHealth.attendance_ready)
            Write-Pbl4Event 'LAUNCHER' 'INFO' 'Các dịch vụ đã chạy ổn định; không khởi động trùng.'
            Write-Output "CLONE_ALREADY_RUNNING profile=$ModelProfile database=$Target web=8081 camera=5100 ai1=5101 web_server=apache"
            return
        }
    } catch {}
}
$portsToCheck=@(8081,5100,5101);if($EnableIoTDeviceApi){$portsToCheck+=8082};foreach($port in $portsToCheck){if(@(Get-Pbl4Listener -Port $port).Count){throw "Port $port is occupied; no process was stopped."}}
New-Item -ItemType Directory -Force -Path $Logs|Out-Null
$webErr=Join-Path $Logs 'apache-8081-error.log'
$null=& (Join-Path $PSScriptRoot 'start_xampp_apache.ps1')
if($NativePythonConsoles){
    # One window for the unmodified Apache access stream; never replay old rows.
    $accessLog=Join-Path $Logs 'apache-8081-access.log'
    $quotedAccessLog=$accessLog.Replace("'", "''")
    $readAccessLog="while(!(Test-Path -LiteralPath '$quotedAccessLog')){Start-Sleep -Milliseconds 200}; Get-Content -LiteralPath '$quotedAccessLog' -Tail 0 -Wait"
    $accessCommand=[Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($readAccessLog))
    Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList @('-NoLogo','-NoProfile','-EncodedCommand',$accessCommand) -WindowStyle Normal
    $relay=Start-Process -FilePath $Python -ArgumentList @('camera_relay.py') -WorkingDirectory $Root -WindowStyle Normal -PassThru
    $ai=Start-Process -FilePath $Python -ArgumentList @('ai_service.py') -WorkingDirectory $Root -WindowStyle Normal -PassThru
    $relayErr='the camera Python console';$aiErr='the AI Python console'
}else{
    $relayOut=Join-Path $Logs "camera-$RunId.stdout.log";$relayErr=Join-Path $Logs "camera-$RunId.stderr.log";$relay=Start-Process -FilePath $Python -ArgumentList @('camera_relay.py') -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput $relayOut -RedirectStandardError $relayErr
    $aiOut=Join-Path $Logs "ai1-$RunId.stdout.log";$aiErr=Join-Path $Logs "ai1-$RunId.stderr.log";$ai=Start-Process -FilePath $Python -ArgumentList @('ai_service.py') -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput $aiOut -RedirectStandardError $aiErr
}
if($EnableIoTDeviceApi){$iotOut=Join-Path $Logs "iot-api-$RunId.stdout.log";$iotErr=Join-Path $Logs "iot-api-$RunId.stderr.log";$iotRouter=Join-Path $Root 'iot_api_router.php';if(!(Test-Path $iotRouter)){throw 'Dedicated IoT API router is missing.'};$iotApi=Start-Process -FilePath $Php -ArgumentList @('-S','0.0.0.0:8082','-t',$Root,$iotRouter) -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput $iotOut -RedirectStandardError $iotErr}else{$iotApi=$null}
$webReady=$false;$aiHealth=$null;$cameraHealth=$null;$iotApiReady=$false;for($i=0;$i -lt 90;$i++){Start-Sleep -Seconds 1;try{$r=Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8081/?action=login' -TimeoutSec 2;if($r.StatusCode -eq 200 -and [string]$r.Headers['Server'] -like 'Apache*'){$webReady=$true}}catch{};try{$aiHealth=Invoke-RestMethod 'http://127.0.0.1:5101/health' -TimeoutSec 2}catch{};try{$cameraHealth=Invoke-RestMethod 'http://127.0.0.1:5100/health' -TimeoutSec 2}catch{};if($EnableIoTDeviceApi){try{$null=Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8082/api/iot/start' -Method GET -TimeoutSec 2}catch{if($_.Exception.Response -and [int]$_.Exception.Response.StatusCode -eq 405){$iotApiReady=$true}}};if($webReady -and $aiHealth.model_ready -and $cameraHealth.service -eq 'clone-camera-relay' -and (!$EnableIoTDeviceApi -or $iotApiReady)){break}}
if(!$webReady){throw "XAMPP Apache web did not become ready; inspect $webErr"};Write-Pbl4Event 'WEB' 'INFO' 'Giao diện Web đã sẵn sàng trên cổng 8081.';if(!$cameraHealth -or $cameraHealth.service -ne "clone-camera-relay"){throw "Clone Camera Relay did not become ready on 5100; inspect $relayErr"};if($EnableIoTDeviceApi -and !$iotApiReady){throw "Dedicated IoT API did not become ready on 8082; inspect $iotErr"};if(!$aiHealth -or !$aiHealth.model_ready -or !$aiHealth.threshold_configuration_valid -or [Math]::Abs([double]$aiHealth.threshold-$threshold)-gt 1e-12 -or $aiHealth.model -ne "buffalo_l_$ModelProfile" -or $aiHealth.model_sha256 -ne $hash -or [int]$aiHealth.embedding_dimensions -ne 512 -or $aiHealth.attendance_ready -or $aiHealth.operating_mode -ne 'PREVIEW_ONLY'){throw "AI1 did not verify the requested model/hash/512D output/manifest threshold and preview-only guard; inspect $aiErr"}
$processes=@((Get-Pbl4ProcessRecord 8081 'apache' (Join-Path $Runtime 'apache\pbl4-8081.conf')),(Get-Pbl4ProcessRecord 5100 'camera-relay' 'camera_relay.py'),(Get-Pbl4ProcessRecord 5101 'ai1' 'ai_service.py'));if($EnableIoTDeviceApi){$processes+=Get-Pbl4ProcessRecord 8082 'iot-api' 'iot_api_router.php'};Save-Pbl4RuntimeState $processes ([string]$aiHealth.operating_mode) ([bool]$aiHealth.attendance_ready)
Write-Pbl4Event 'LAUNCHER' 'INFO' 'Toàn bộ dịch vụ đã được kiểm tra và sẵn sàng.'
$iotStatus=if($EnableIoTDeviceApi){'enabled:8082'}else{'disabled'};Write-Output "CLONE_READY profile=$ModelProfile database=$Target server=127.0.0.1:3306 model_sha256=$hash web=http://127.0.0.1:8081/ ai1=http://127.0.0.1:5101/health camera_relay=5100 camera_api_ready=true web_server=apache iot_api=$iotStatus crud_writes=enabled kiosk_auto_pilot_requested=$($env:KIOSK_AUTO_PILOT_ENABLED -eq '1') local_camera_attendance_opt_in=$($env:PBL4_LOCAL_CAMERA_ATTENDANCE -eq '1') legacy_employee_id_api=disabled device_api_token_configured=$([bool]($env:DEVICE_API_TOKEN -and $env:DEVICE_API_TOKEN.Length -ge 32))"

} finally {
    try{$startupMutex.ReleaseMutex()}catch{}
    $startupMutex.Dispose()
}
