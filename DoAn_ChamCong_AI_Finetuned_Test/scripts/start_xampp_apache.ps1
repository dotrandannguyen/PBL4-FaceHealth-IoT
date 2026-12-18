[CmdletBinding()]
param([ValidateSet(8081,18081)][int]$Port=8081)
$ErrorActionPreference='Stop'
$Root=(Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$ApacheRoot='C:\xampp\apache'
$Apache=Join-Path $ApacheRoot 'bin\httpd.exe'
if(!(Test-Path -LiteralPath $Apache)){throw 'XAMPP Apache was not found.'}
$Runtime=Join-Path $Root 'runtime\apache'
$Empty=Join-Path $Runtime 'empty'
$Logs=Join-Path $Root 'runtime\logs'
New-Item -ItemType Directory -Force -Path $Runtime,$Empty,$Logs | Out-Null
$Config=Join-Path $Runtime "pbl4-$Port.conf"
$SlashRoot=$Root.Replace('\','/')
$SlashRuntime=$Runtime.Replace('\','/')
$SlashEmpty=$Empty.Replace('\','/')
$SlashLogs=$Logs.Replace('\','/')
$ConfigBody=@"
ServerRoot "C:/xampp/apache"
ServerName 127.0.0.1:$Port
Listen 127.0.0.1:$Port
PidFile "$SlashRuntime/httpd-$Port.pid"
ErrorLog "$SlashLogs/apache-$Port-error.log"
LogLevel warn
LoadModule authz_core_module modules/mod_authz_core.so
LoadModule authz_host_module modules/mod_authz_host.so
LoadModule alias_module modules/mod_alias.so
LoadModule mime_module modules/mod_mime.so
LoadModule log_config_module modules/mod_log_config.so
LoadModule setenvif_module modules/mod_setenvif.so
SetEnvIfExpr "%{QUERY_STRING} =~ /(?:^|&)action=([a-z0-9_-]{1,48})(?:&|$)/" pbl4_action=`$1
LogFormat "%t \"%m %<U %H\" %>s %b action=%{pbl4_action}e" pbl4
CustomLog "$SlashLogs/apache-$Port-access.log" pbl4
LoadModule rewrite_module modules/mod_rewrite.so
LoadFile "C:/xampp/php/php8ts.dll"
LoadFile "C:/xampp/php/libpq.dll"
LoadFile "C:/xampp/php/libsqlite3.dll"
LoadModule php_module "C:/xampp/php/php8apache2_4.dll"
PHPINIDir "C:/xampp/php"
TypesConfig conf/mime.types
ServerSignature Off
TraceEnable Off
DocumentRoot "$SlashEmpty"
<Directory />
    AllowOverride None
    Options None
    Require all denied
</Directory>
<Directory "$SlashEmpty">
    Require local
</Directory>
<Directory "$SlashRoot">
    <Files "index.php">
        SetHandler application/x-httpd-php
        Require local
    </Files>
</Directory>
<Directory "$SlashRoot/public">
    Require all denied
    <FilesMatch "(?i)^(?!\.)(?!.*\.php)[a-z0-9_.-]+\.(css|js|png|jpe?g|gif|svg|ico|webp|woff2?)$">
        SetHandler None
        Require local
    </FilesMatch>
</Directory>
RewriteEngine On
RewriteCond "%{REQUEST_URI}" "!^/api/ui-event/(?:tab|button)$"
RewriteRule "^/(?:api(?:/.*)?)?$" "/index.php" [PT,L]
AliasMatch "^/api/ui-event/(?:tab|button)$" "$SlashRoot/index.php"
AliasMatch "^/index\.php$" "$SlashRoot/index.php"
Alias "/public/" "$SlashRoot/public/"
"@
[IO.File]::WriteAllText($Config,$ConfigBody,[Text.UTF8Encoding]::new($false))
# Syntax validation must not convert Apache's routine stderr into a terminating PS error.
& $Apache -f $Config -t
if($LASTEXITCODE -ne 0){throw 'PBL4 Apache configuration failed validation.'}
$env:KIOSK_ADMIN_CONFIRM_WRITES_ENABLED='0'
if(!$env:AI1_BASE_URL){$env:AI1_BASE_URL='http://127.0.0.1:5101'}
if(!$env:AI1_SERVICE_URL){$env:AI1_SERVICE_URL=$env:AI1_BASE_URL}
if(!$env:CAMERA_FRAME_URL){$env:CAMERA_FRAME_URL='http://127.0.0.1:5100/internal/camera/frame'}
$start=@{FilePath=$Apache;ArgumentList=('-f "'+$Config+'"');WorkingDirectory=$ApacheRoot;WindowStyle='Hidden';PassThru=$true;RedirectStandardOutput=(Join-Path $Logs "apache-$Port.stdout.log");RedirectStandardError=(Join-Path $Logs "apache-$Port.stderr.log")}
$proc=Start-Process @start
[pscustomobject]@{Id=$proc.Id;Port=$Port;Config=$Config}
