@echo off
setlocal
set "APP=%~dp0DoAn_ChamCong_AI_Finetuned_Test"
set "LAUNCHER=%APP%\tools\start_pbl4_hidden.ps1"
if not exist "%LAUNCHER%" (
  echo PBL4 launcher was not found: "%LAUNCHER%"
  exit /b 2
)
start "PBL4 Startup" powershell.exe -NoLogo -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "%LAUNCHER%"
endlocal
exit /b 0