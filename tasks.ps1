param([ValidateSet("dev","test","lint","build")] [string]$Task="dev")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$python = if (Test-Path ".venv\Scripts\python.exe") {".venv\Scripts\python.exe"} else {"python"}
switch ($Task) {
 "dev" { & $python main.py dashboard --demo }
 "test" { & $python -m pytest -q }
 "lint" { & $python -m ruff check --select F,I . }
 "build" { git archive --format=zip --prefix=indus-fb-agent/ --output=indus-fb-agent.zip HEAD }
}
exit $LASTEXITCODE
