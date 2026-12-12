@echo off
rem Lanzador para Windows: ejecuta check.py con el Python que dejo bootstrap.
setlocal
set "PY=python"
if exist "%~dp0..\.tools\python-path" set /p PY=<"%~dp0..\.tools\python-path"
"%PY%" "%~dp0check.py" %*
exit /b %ERRORLEVEL%
