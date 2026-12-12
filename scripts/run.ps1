# Lanzador para Windows: run.ps1 <script.py> [args...]
# Ejecuta un script de scripts/ (o una ruta) con el primer Python 3.8+ que encuentre; si no
# hay ninguno, instala uno en .tools/python (ver _python.ps1).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
. (Join-Path $PSScriptRoot '_python.ps1')

if ($args.Count -lt 1) {
    [Console]::Error.WriteLine('uso: run.ps1 <script.py> [args...]')
    exit 2
}
$script = [string]$args[0]
$rest = @($args | Select-Object -Skip 1)
$inScripts = Join-Path $PSScriptRoot $script
if ((-not [IO.Path]::IsPathRooted($script)) -and (Test-Path -LiteralPath $inScripts)) { $script = $inScripts }

$python = @(Get-ToolchainPython $PSScriptRoot)
$exe = $python[0]
$prefix = @($python | Select-Object -Skip 1)
& $exe @prefix $script @rest
exit $LASTEXITCODE
