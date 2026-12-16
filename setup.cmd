@echo off
setlocal
cd /d "%~dp0"
py -3.12 -m venv .venv || goto error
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
