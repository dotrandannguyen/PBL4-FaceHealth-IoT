@echo off
setlocal
set "MONITOR=%~dp0DoAn_ChamCong_AI_Finetuned_Test\tools\demo_logs.ps1"
if not exist "%MONITOR%" (
  echo PBL4 log monitor was not found: "%MONITOR%"
  exit /b 2
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%MONITOR%"
exit /b %ERRORLEVEL%