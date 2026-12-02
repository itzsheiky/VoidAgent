@echo off
setlocal
cd /d "%~dp0"

set "LOG_DIR=%~dp0logs"
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"
set "STARTUP_LOG=%LOG_DIR%\startup.log"

set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
set "PYTHONW_EXE=%~dp0.venv\Scripts\pythonw.exe"

if not exist "%PYTHON_EXE%" (
    echo [%date% %time%] VoidAgent Python environment is missing at "%PYTHON_EXE%">>"%STARTUP_LOG%"
    echo VoidAgent Python environment is missing. See D:\VoidAgent\logs\startup.log.
    if /i not "%~1"=="--background" (
        pause
    )
    exit /b 1
)

if /i "%~1"=="--background" (
    if exist "%PYTHONW_EXE%" (
        start "" "%PYTHONW_EXE%" -m voidagent.desktop_app
    ) else (
        "%PYTHON_EXE%" -m voidagent.desktop_app 1>>"%LOG_DIR%\desktop-stdout.log" 2>>"%STARTUP_LOG%"
    )
    exit /b 0
)

"%PYTHON_EXE%" -m voidagent.desktop_app %* 2>>"%STARTUP_LOG%"
if errorlevel 1 (
    echo VoidAgent could not start. Details: %STARTUP_LOG%
    pause
    exit /b %errorlevel%
)
exit /b 0
