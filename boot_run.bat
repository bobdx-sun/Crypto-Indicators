@echo off
REM boot_run.bat - entry point for the logon scheduled task "CryptoIndicatorsServer".
REM
REM Runs the full boot sequence (ETL -> start server -> trigger GitHub Actions ->
REM detailed record). See boot_run.ps1 for what it does and the env overrides.
REM
REM NOTE: pure ASCII on purpose (cmd.exe reads .bat files in the OEM code page).

setlocal
cd /d "%~dp0"

chcp 65001 > nul
set "PYTHONIOENCODING=utf-8"

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0boot_run.ps1" %*
exit /b %ERRORLEVEL%
