@echo off
rem Lanzador para Windows: run.cmd <script.py> [args...]. Ejecuta un script de scripts\ con Python.
rem PSModulePath heredado de PowerShell 7 rompe los cmdlets de Windows PowerShell 5.1.
setlocal
set "PSModulePath="
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1" %*
exit /b %ERRORLEVEL%
