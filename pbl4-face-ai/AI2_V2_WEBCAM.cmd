@echo off
setlocal
pushd "%~dp0"
set "AI2_PYTHON=..\.pbl4-run\ai2-temporal\venv\Scripts\python.exe"
if not exist "%AI2_PYTHON%" (
    echo AI2 runtime missing. See docs\AI2_V2_REPORT.md.
    popd
    pause
    exit /b 1
)
"%AI2_PYTHON%" -B -m src.ai2_v2_webcam %*
set "AI2_RESULT=%ERRORLEVEL%"
popd
if not "%AI2_RESULT%"=="0" pause
exit /b %AI2_RESULT%
