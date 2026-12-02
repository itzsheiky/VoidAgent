$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
Set-Location $project

$venvPython = Join-Path $project '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $venvPython)) {
    $python312 = $null
    foreach ($line in (& py -0p 2>$null)) {
        if ($line -match '3\.12.*?\s+(.+python\.exe)\s*$') { $python312 = $Matches[1]; break }
    }
    if (-not $python312) { throw 'Python 3.12 was not found. Install Python 3.12 and retry.' }
    & $python312 -m venv (Join-Path $project '.venv')
}

& $venvPython -c 'import httpx, pydantic, psutil, fastapi, playwright, pyautogui, pywinauto, win32file, PIL, cv2' 2>$null
if ($LASTEXITCODE -ne 0) { & $venvPython -m pip install -e "$project[api,browser,desktop]" }
& $venvPython -m voidagent @args
exit $LASTEXITCODE
