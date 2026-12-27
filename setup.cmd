@echo off
setlocal
cd /d "%~dp0"
set "PYTHON_CMD=py -3.12"
py -3.12 -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if not errorlevel 1 goto found
set "PYTHON_CMD=python"
python -c "import sys; sys.exit(sys.version_info[:2] != (3, 12))" >nul 2>&1
if not errorlevel 1 goto found
echo Python 3.12 was not found. Install it with the py launcher or add Python 3.12 to PATH.
if /i "%~1"=="--check-python" exit /b 1
goto error
:found
echo Using %PYTHON_CMD%
if /i "%~1"=="--check-python" exit /b 0
%PYTHON_CMD% -m venv .venv || goto error
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto error
if not exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" if not exist "%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe" if not exist "%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe" (
 .venv\Scripts\python.exe -m playwright install chrome || goto error
)
if not exist .env copy .env.example .env
if not exist config\company.yaml copy config\schema.yaml config\company.yaml
if not exist config\limits.yaml copy config\baseline.yaml config\limits.yaml
if not exist state mkdir state
echo Setup complete. Fill .env, run indus login, then indus dashboard.
echo To preview locally run indus dashboard --demo.
pause
exit /b 0
:error
echo Setup failed. Check Python 3.12, network and Chrome.
pause
exit /b 1
