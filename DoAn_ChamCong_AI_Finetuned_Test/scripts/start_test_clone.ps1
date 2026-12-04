[CmdletBinding()]
param([ValidateSet('finetuned','original')][string]$ModelProfile='finetuned')
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
Set-Location -LiteralPath $Root
$EnvFile=Join-Path $Root '.env'
$Runtime=Join-Path $Root 'runtime'
$Logs=Join-Path $Runtime 'logs'
$Manifest=Join-Path $Root 'models\model_profiles.json'
$Python=Join-Path $Root '.venv\Scripts\python.exe'
$Php='C:\xampp\php\php.exe'
if(!(Test-Path $EnvFile) -or !(Test-Path $Manifest) -or !(Test-Path $Python) -or !(Test-Path $Php)){throw 'Clone, Python, XAMPP PHP, or model configuration is missing.'}
foreach($line in [IO.File]::ReadAllLines($EnvFile)){$text=$line.Trim();if(!$text -or $text.StartsWith('#')){continue};$i=$text.IndexOf('=');if($i -lt 1){continue};$name=$text.Substring(0,$i).Trim();$value=$text.Substring($i+1).Trim();if($name -match '^[A-Za-z_][A-Za-z0-9_]*$'){[Environment]::SetEnvironmentVariable($name,$value,'Process')}}
$Target='doan_chamcong_ai_finetuned_test'
$DbExe='C:\xampp\mysql\bin\mysqld.exe'
$DbConfig=Join-Path $Root 'scripts\mariadb_finetuned.ini'
$DbData='C:\xampp\mysql\data_pbl4_finetuned'
$DbPidPath=Join-Path $Runtime 'pbl4_finetuned_mariadb.pid'
if(!(Test-Path $DbExe) -or !(Test-Path $DbConfig) -or !(Test-Path $DbData)){throw 'Isolated XAMPP-compatible MariaDB installation is incomplete.'}
New-Item -ItemType Directory -Force -Path $Logs|Out-Null
$dbListener=Get-NetTCPConnection -State Listen -LocalPort 3306 -ErrorAction SilentlyContinue
if($dbListener){
    $expectedPid=0
    if(Test-Path $DbPidPath){[void][int]::TryParse((Get-Content -LiteralPath $DbPidPath -Raw).Trim(),[ref]$expectedPid)}
    foreach($entry in $dbListener){
        $owner=Get-CimInstance Win32_Process -Filter ("ProcessId={0}" -f $entry.OwningProcess) -ErrorAction SilentlyContinue
        if(!$owner -or $entry.OwningProcess -ne $expectedPid -or $owner.ExecutablePath -ne $DbExe -or $owner.CommandLine -notlike "*$DbConfig*"){throw 'Port 3306 belongs to an unverified process; refusing to stop it.'}
    }
}else{
    $otherDb=Get-CimInstance Win32_Process -Filter "Name='mysqld.exe'" -ErrorAction SilentlyContinue | Where-Object { $_.ExecutablePath -ne $DbExe -or $_.CommandLine -notlike "*$DbConfig*" }
    if($otherDb){throw 'An unverified mysqld.exe exists; refusing to start another.'}
    $dbOut=Join-Path $Logs 'pbl4_finetuned_mariadb.stdout.log'
    $dbErr=Join-Path $Logs 'pbl4_finetuned_mariadb.stderr.log'
    $dbProcess=Start-Process -FilePath $DbExe -ArgumentList @("--defaults-file=$DbConfig",'--console') -WorkingDirectory (Split-Path $DbExe) -WindowStyle Hidden -PassThru -RedirectStandardOutput $dbOut -RedirectStandardError $dbErr
    Set-Content -LiteralPath $DbPidPath -Value $dbProcess.Id -Encoding ascii
    $dbReady=$false
    for($i=0;$i -lt 45;$i++){
        if($dbProcess.HasExited){break}
        $tcp=New-Object System.Net.Sockets.TcpClient
        try{$tcp.Connect('127.0.0.1',3306);$dbReady=$true;break}catch{}finally{$tcp.Dispose()}
        Start-Sleep -Seconds 1
    }
    if(!$dbReady){throw "Isolated MariaDB failed; see $dbErr and C:\xampp\mysql\data_pbl4_finetuned\mariadb_error.log"}
}
if($env:MARIADB_HOST -ne '127.0.0.1' -or $env:MARIADB_PORT -ne '3306' -or $env:MARIADB_DATABASE -ne $Target -or $env:MARIADB_USER -ne 'pbl4_finetuned_app' -or [string]::IsNullOrWhiteSpace($env:MARIADB_PASSWORD)){throw 'Clone DB boundary must be local isolated MariaDB 10.4 on port 3306, the exact clone schema, and its scoped app account.'}
if($env:APP_DB_WRITES_ENABLED -ne '1' -or $env:KIOSK_AUTO_PILOT_ENABLED -ne '1'){throw 'Persistent local configuration must enable CRUD and the server-validated kiosk AUTO PILOT.'}
if([string]::IsNullOrWhiteSpace($env:DEVICE_API_TOKEN) -or $env:DEVICE_API_TOKEN.Length -lt 64){throw 'A persistent device API token of at least 64 characters is required; refusing an unauthenticated IoT startup.'}
$profiles=Get-Content -LiteralPath $Manifest -Raw|ConvertFrom-Json;$profile=$profiles.profiles.$ModelProfile;if(!$profile){throw 'Requested model profile is not configured.'};$model=Join-Path $Root $profile.recognition_onnx;if(!(Test-Path $model)){throw 'Model ONNX is missing.'};$hash=(Get-FileHash $model -Algorithm SHA256).Hash.ToLowerInvariant();if($hash -ne ([string]$profile.sha256).ToLowerInvariant()){throw 'ONNX SHA-256 does not match model profile.'};if($ModelProfile -eq 'finetuned' -and $hash -ne '38bcf8038914effe0b6172012d5d76dbf183c5c5025edac0ee7656cdec1e1373'){throw 'Fine-tuned ONNX hash does not match the handed-off file.'}
$thresholdProperty=$profile.PSObject.Properties['threshold_reference'];if(!$thresholdProperty -or $null -eq $thresholdProperty.Value){throw 'Model profile threshold_reference is missing.'};$threshold=[double]::Parse([string]$thresholdProperty.Value,[Globalization.CultureInfo]::InvariantCulture);if([double]::IsNaN($threshold)-or[double]::IsInfinity($threshold)-or$threshold-lt-1-or$threshold-gt 1){throw 'Model profile threshold_reference is outside [-1, 1].'}
$env:FACE_MODEL=$ModelProfile;$env:FACE_RECOGNITION_THRESHOLD=$threshold.ToString('R',[Globalization.CultureInfo]::InvariantCulture);$env:FACE_EMBEDDING_NAMESPACE=if($ModelProfile -eq 'finetuned'){'finetuned'}else{'original'};$env:KIOSK_ADMIN_CONFIRM_WRITES_ENABLED='0';$env:CAMERA_SERVICE_PORT='5100';$env:AI1_PORT='5101';$env:AI1_BASE_URL='http://127.0.0.1:5101';$env:AI1_SERVICE_URL='http://127.0.0.1:5101';$env:PHP_FACE_GALLERY_URL='http://127.0.0.1:8081/?action=internal_face_gallery';$env:FLASK_CAMERA_FRAME_URL='http://127.0.0.1:5100/internal/camera/frame';$env:CAMERA_FRAME_URL=$env:FLASK_CAMERA_FRAME_URL
$pdoCheck=& $Php -r 'require "Service/Environment.php"; ProjectEnvironment::loadFile(".env"); require "Model/Database/Database.php"; Database::assertFineTunedCloneConnection(); $pdo=Database::getConnection(); echo $pdo->query("SELECT DATABASE()")->fetchColumn(), "\t", $pdo->query("SELECT CURRENT_USER()")->fetchColumn();' 2>&1;if($LASTEXITCODE -ne 0 -or -not([string]$pdoCheck).StartsWith($Target+[char]9) -or [string]::Join(' ',$pdoCheck) -notmatch 'pbl4_finetuned_app@127\.0\.0\.1'){throw "Application account is not connected to the exact XAMPP clone: $($pdoCheck -join ' ')"}
$schemaCheck=& $Php -r 'require "Service/Environment.php"; ProjectEnvironment::loadFile(".env"); require "Model/Database.php"; $pdo=Database::getConnection(); $checks=$pdo->query("SELECT (SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=\"NhanVien\" AND COLUMN_NAME=\"DaXoa\") AS soft_delete_column, (SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME=\"FaceEmbedding_Finetuned\" AND TABLE_TYPE=\"BASE TABLE\") AS gallery_table")->fetch(PDO::FETCH_ASSOC); if((int)$checks["soft_delete_column"]!==1 || (int)$checks["gallery_table"]!==1){fwrite(STDERR,"Clone schema is incomplete; run a reviewed clone-only migration.");exit(2);} echo "CLONE_SCHEMA_OK";' 2>&1;if($LASTEXITCODE -ne 0 -or [string]::Join('',$schemaCheck) -notmatch 'CLONE_SCHEMA_OK'){throw 'Clone schema check failed; refusing startup.'}
foreach($port in @(8081,5100,5101)){if(@(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue).Count){throw "Port $port is occupied; no process was stopped."}}
New-Item -ItemType Directory -Force -Path $Logs|Out-Null
$webOut=Join-Path $Logs 'mysql_clone_php.stdout.log';$webErr=Join-Path $Logs 'mysql_clone_php.stderr.log';$web=Start-Process -FilePath $Php -ArgumentList @('-S','127.0.0.1:8081','-t',$Root,(Join-Path $Root 'index.php')) -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput $webOut -RedirectStandardError $webErr
$relayOut=Join-Path $Logs 'mysql_clone_camera.stdout.log';$relayErr=Join-Path $Logs 'mysql_clone_camera.stderr.log';$relay=Start-Process -FilePath $Python -ArgumentList @('camera_relay.py') -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput $relayOut -RedirectStandardError $relayErr
$aiOut=Join-Path $Logs 'mysql_clone_ai1.stdout.log';$aiErr=Join-Path $Logs 'mysql_clone_ai1.stderr.log';$ai=Start-Process -FilePath $Python -ArgumentList @('ai_service.py') -WorkingDirectory $Root -WindowStyle Hidden -PassThru -RedirectStandardOutput $aiOut -RedirectStandardError $aiErr
$webReady=$false;$aiHealth=$null;$cameraHealth=$null;for($i=0;$i -lt 90;$i++){Start-Sleep -Seconds 1;try{$r=Invoke-WebRequest -UseBasicParsing 'http://127.0.0.1:8081/?action=login' -TimeoutSec 2;if($r.StatusCode -eq 200){$webReady=$true}}catch{};try{$aiHealth=Invoke-RestMethod 'http://127.0.0.1:5101/health' -TimeoutSec 2}catch{};try{$cameraHealth=Invoke-RestMethod 'http://127.0.0.1:5100/health' -TimeoutSec 2}catch{};if($webReady -and $aiHealth.model_ready -and $cameraHealth.service -eq 'clone-camera-relay'){break}}
if(!$webReady){throw "PHP web did not become ready; inspect $webErr"};if(!$cameraHealth -or $cameraHealth.service -ne "clone-camera-relay"){throw "Clone Camera Relay did not become ready on 5100; inspect $relayErr"};if(!$aiHealth -or !$aiHealth.model_ready -or !$aiHealth.threshold_configuration_valid -or [Math]::Abs([double]$aiHealth.threshold-$threshold)-gt 1e-12 -or $aiHealth.model -ne "buffalo_l_$ModelProfile" -or $aiHealth.model_sha256 -ne $hash -or [int]$aiHealth.embedding_dimensions -ne 512 -or $aiHealth.attendance_ready -or $aiHealth.operating_mode -ne 'PREVIEW_ONLY'){throw "AI1 did not verify the requested model/hash/512D output/manifest threshold and preview-only guard; inspect $aiErr"}
$deviceTokenConfigured = -not [string]::IsNullOrWhiteSpace($env:DEVICE_API_TOKEN) -and $env:DEVICE_API_TOKEN.Length -ge 32
$state=[pscustomobject]@{Root=$Root;Database=$Target;DatabaseHost='127.0.0.1';DatabasePort=3306;ModelProfile=$ModelProfile;ModelSha256=$hash;AppDbWritesEnabled=$true;KioskAutoPilotEnabled=$true;LegacyEmployeeIdAttendanceApiEnabled=$false;DeviceApiTokenConfigured=$deviceTokenConfigured;Ai1OperatingMode=[string]$aiHealth.operating_mode;Ai1AttendanceReady=[bool]$aiHealth.attendance_ready;Processes=@(@{Name='php';Id=$web.Id;Port=8081;Path=$Php;Script='index.php';Started=$web.StartTime.ToString('o')},@{Name='camera-relay';Id=$relay.Id;Port=5100;Path=$Python;Script='camera_relay.py';Started=$relay.StartTime.ToString('o')},@{Name='ai1';Id=$ai.Id;Port=5101;Path=$Python;Script='ai_service.py';Started=$ai.StartTime.ToString('o')});StartedAt=(Get-Date).ToString('o')};$state|ConvertTo-Json -Depth 5|Set-Content -LiteralPath (Join-Path $Runtime 'clone_services.json') -Encoding utf8
Write-Output "CLONE_READY profile=$ModelProfile database=$Target server=127.0.0.1:3306 model_sha256=$hash web=http://127.0.0.1:8081/ ai1=http://127.0.0.1:5101/health camera_relay=5100 camera_api_ready=true crud_writes=enabled kiosk_auto_pilot=enabled legacy_employee_id_api=disabled device_api_token_configured=$([bool]($env:DEVICE_API_TOKEN -and $env:DEVICE_API_TOKEN.Length -ge 32))"
