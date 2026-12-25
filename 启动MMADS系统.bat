@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 goto failed

set "PYTHON_EXE=python"
if exist "%~dp0.venv\Scripts\python.exe" set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if exist "%~dp0.conda\python.exe" set "PYTHON_EXE=%~dp0.conda\python.exe"
set "YOLO_AUTOINSTALL=false"
set "PYTHONDONTWRITEBYTECODE=1"

curl.exe --noproxy "*" -fsS --max-time 3 http://127.0.0.1:8000/api/registrationCapabilities >nul 2>&1
if not errorlevel 1 goto frontend

"%PYTHON_EXE%" -c "import fastapi, uvicorn" >nul 2>&1
if errorlevel 1 goto python_missing
echo Starting backend on port 8000...
start "MMADS Backend - 8000" /D "%~dp0." "%ComSpec%" /d /k ""%PYTHON_EXE%" -B -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000"
if errorlevel 1 goto failed

:frontend
curl.exe --noproxy "*" -fsS --max-time 3 http://127.0.0.1:8092/ >nul 2>&1
if not errorlevel 1 goto wait_ready

if not exist "%~dp0frontend\node_modules\vite\bin\vite.js" goto frontend_missing
where node.exe >nul 2>&1
if errorlevel 1 goto node_missing
echo Starting frontend on port 8092...
start "MMADS Frontend - 8092" /D "%~dp0frontend" "%ComSpec%" /d /k "node.exe node_modules\vite\bin\vite.js --host 127.0.0.1 --port 8092 --strictPort"
if errorlevel 1 goto failed

:wait_ready
echo Waiting for local services...
powershell.exe -NoProfile -Command "$deadline=(Get-Date).AddSeconds(90); while ((Get-Date) -lt $deadline) { try { $null=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/api/registrationCapabilities' -TimeoutSec 2; $null=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8092/api/registrationCapabilities' -TimeoutSec 2; exit 0 } catch { Start-Sleep -Seconds 2 } }; exit 1"
if errorlevel 1 goto failed

echo MMADS is ready: http://localhost:8092
if /i "%~1"=="--no-browser" exit /b 0
start "" "http://localhost:8092"
exit /b 0

:python_missing
echo Python environment is missing backend dependencies. See README.md.
goto failed

:frontend_missing
echo Frontend dependencies are missing. Run npm ci in the frontend folder.
goto failed

:node_missing
echo Node.js is required. See README.md.
goto failed

:failed
echo Startup failed. Check the backend and frontend terminal windows for details.
if /i "%~1"=="--no-browser" exit /b 1
pause
exit /b 1
