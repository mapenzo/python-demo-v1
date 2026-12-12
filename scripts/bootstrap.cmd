@echo off
rem Lanzador para Windows: llama a bootstrap.ps1 sin depender de la politica de ejecucion.
rem PSModulePath heredado de PowerShell 7 rompe los cmdlets de Windows PowerShell 5.1.
setlocal
set "PSModulePath="
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0bootstrap.ps1" %*
exit /b %ERRORLEVEL%
