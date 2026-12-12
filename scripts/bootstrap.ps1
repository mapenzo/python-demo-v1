# Lanzador para Windows: ejecuta scripts/bootstrap.py con el primer Python 3.8+ que
# encuentre. Si no hay ninguno, descarga uv (fijado en scripts/pins.json, con SHA256),
# instala Python 3.12 en .tools/python y lo usa (ver _python.ps1). Toda la logica esta
# en bootstrap.py.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. (Join-Path $PSScriptRoot '_python.ps1')

$python = @(Get-ToolchainPython $PSScriptRoot)
$exe = $python[0]
$prefix = @($python | Select-Object -Skip 1)
& $exe @prefix (Join-Path $PSScriptRoot 'bootstrap.py') @args
exit $LASTEXITCODE
