$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
Set-Location $project
$python = Join-Path $project '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run scripts/run-windows.ps1 once to create the project environment.' }
& $python -c 'import fastapi, uvicorn, playwright, pyautogui, pywinauto, win32file, PIL, cv2' 2>$null
if ($LASTEXITCODE -ne 0) { & $python -m pip install -e "$project[api,browser,desktop]" }
& $python -m voidagent.gui @args
exit $LASTEXITCODE
