@echo off
setlocal
call "%~dp0VoidAgent.cmd" %*
exit /b %errorlevel%
