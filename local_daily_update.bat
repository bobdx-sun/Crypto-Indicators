@echo off
REM local_daily_update.bat - daily BTC / ETH ETL on this machine.
REM
REM Normally invoked by the Windows scheduled task "CryptoIndicatorsDailyETL".
REM Can also be run by double-clicking. Logs go to logs\local_etl.log (gitignored).
REM
REM NOTE: this file is deliberately pure ASCII. cmd.exe reads .bat files in the
REM OEM code page, so non-ASCII bytes would be garbled. See README for details.

setlocal
cd /d "%~dp0"

REM Log in UTF-8. cmd redirects in the OEM code page, which garbles the Chinese
REM output of etl.py unless the console code page and Python agree.
chcp 65001 > nul
set "PYTHONIOENCODING=utf-8"

REM Pick an interpreter: PYTHON_EXE override, then the known 3.11 install, then PATH.
set "PY="
if defined PYTHON_EXE if exist "%PYTHON_EXE%" set "PY=%PYTHON_EXE%"
if not defined PY set "PY=C:\Users\bobdx\AppData\Local\Programs\Python\Python311\python.exe"
if not exist "%PY%" set "PY=python"

if not exist logs mkdir logs
set "LOG=logs\local_etl.log"

REM ETL mode: auto (default) | incr | full. boot_run.ps1 sets ETL_MODE explicitly.
if not defined ETL_MODE set "ETL_MODE=auto"

echo [%DATE% %TIME%] ===== start (python: %PY%) =====>> "%LOG%"

for %%A in (btc eth) do (
  echo [%DATE% %TIME%] --- %%A --- >> "%LOG%"
  "%PY%" backend\etl.py --asset %%A --mode %ETL_MODE% >> "%LOG%" 2>&1
  if errorlevel 1 (
    echo [%DATE% %TIME%] FAILED: %%A ETL returned a non-zero exit code >> "%LOG%"
    echo [%DATE% %TIME%] ===== end with error ===== >> "%LOG%"
    exit /b 1
  )
)

echo [%DATE% %TIME%] ===== done ===== >> "%LOG%"
exit /b 0
