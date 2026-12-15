@echo off
REM start_server.bat - start the local FastAPI dashboard on http://localhost:8000
REM
REM Normally invoked by the Windows scheduled task "CryptoIndicatorsServer" at logon.
REM Can also be run by double-clicking. Logs go to logs\server.log (gitignored).
REM
REM NOTE: this file is deliberately pure ASCII. cmd.exe reads .bat files in the
REM OEM code page, so non-ASCII bytes would be garbled. See README for details.

setlocal
cd /d "%~dp0"

REM Log in UTF-8. cmd redirects in the OEM code page, which garbles the Chinese
REM output of the API unless the console code page and Python agree.
chcp 65001 > nul
set "PYTHONIOENCODING=utf-8"

REM Pick an interpreter: PYTHON_EXE override, then the known 3.11 install, then PATH.
set "PY="
if defined PYTHON_EXE if exist "%PYTHON_EXE%" set "PY=%PYTHON_EXE%"
if not defined PY set "PY=C:\Users\bobdx\AppData\Local\Programs\Python\Python311\python.exe"
if not exist "%PY%" set "PY=python"

if not exist logs mkdir logs
REM Two separate logs on purpose: uvicorn holds its stdout handle open for the
REM whole session, so if it wrote to the same file this script could no longer
REM append its own "done" line ("file is being used by another process").
set "LOG=logs\server.log"
set "ULOG=%~dp0logs\server_uvicorn.log"
set "UERR=%~dp0logs\server_uvicorn.err.log"
set "PORT=8000"

REM At logon the machine is still busy (network not up yet). Give it a moment.
REM Skipped when double-clicked manually: SKIP_DELAY=1 avoids the wait.
REM NOTE: use ping for the delay, NOT timeout - timeout fails when stdin is
REM redirected, which is exactly the case under a scheduled task.
if not defined SKIP_DELAY ping -n 21 127.0.0.1 > nul

REM Already running? Do not start a second copy (port would be taken).
netstat -ano | findstr /C:"LISTENING" | findstr /C:":%PORT% " > nul
if not errorlevel 1 (
  echo [%DATE% %TIME%] port %PORT% already listening, nothing to do >> "%LOG%"
  exit /b 0
)

echo [%DATE% %TIME%] ===== start (python: %PY%) =====>> "%LOG%"

REM Detached + minimised so the console does not sit on the desktop all day.
REM Start-Process (not "start") because only it reliably redirects the child's
REM stdout/stderr to a file - without that, a failed start leaves no reason in
REM the log. PYTHONUNBUFFERED flushes uvicorn's startup lines immediately.
set "PYTHONUNBUFFERED=1"
powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath '%PY%' -ArgumentList '-m','uvicorn','main:app','--app-dir','backend','--host','127.0.0.1','--port','%PORT%' -WorkingDirectory '%~dp0' -WindowStyle Minimized -RedirectStandardOutput '%ULOG%' -RedirectStandardError '%UERR%'"

REM Give uvicorn a few seconds, then confirm it answers.
ping -n 9 127.0.0.1 > nul
curl -s -o nul -w "%%{http_code}" http://127.0.0.1:%PORT%/ > "%TEMP%\ci_health.txt" 2> nul
set /p CODE=<"%TEMP%\ci_health.txt"
del "%TEMP%\ci_health.txt" > nul 2>&1

if "%CODE%"=="200" goto ok

echo [%DATE% %TIME%] ===== end with error (http %CODE%) ===== >> "%LOG%"
exit /b 1

:ok
echo [%DATE% %TIME%] ===== done (http %CODE%) ===== >> "%LOG%"
exit /b 0
