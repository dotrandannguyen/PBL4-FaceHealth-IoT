@echo off
setlocal
set "CANONICAL=%~dp0START_PBL4.bat"
if not exist "%CANONICAL%" set "CANONICAL=%~dp0..\START_PBL4.bat"
if not exist "%CANONICAL%" (
  echo Canonical PBL4 launcher was not found: "%CANONICAL%"
  exit /b 2
)
call "%CANONICAL%"
exit /b %ERRORLEVEL%
