$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\pythonw.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'VoidAgent environment is missing.' }
Start-Process -FilePath $python -ArgumentList @('-m','voidagent.desktop_app') -WorkingDirectory $project -WindowStyle Normal
