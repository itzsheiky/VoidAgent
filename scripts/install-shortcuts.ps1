$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
$shell = New-Object -ComObject WScript.Shell
$targets = @([Environment]::GetFolderPath('Desktop'), (Join-Path ([Environment]::GetFolderPath('StartMenu')) 'Programs'))
foreach ($folder in $targets) {
    $shortcut = $shell.CreateShortcut((Join-Path $folder 'VoidAgent.lnk'))
    $shortcut.TargetPath = Join-Path $project 'VoidAgent.cmd'
    $shortcut.Arguments = ''
    $shortcut.WorkingDirectory = $project
    $icon = Join-Path $project 'frontend\voidagent.ico'
    if (Test-Path -LiteralPath $icon) { $shortcut.IconLocation = $icon }
    $shortcut.Description = 'VoidAgent — local Windows AI agent'
    $shortcut.Save()
}
