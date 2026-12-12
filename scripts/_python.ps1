# Lo cargan bootstrap.ps1 y run.ps1 con ". _python.ps1". Solo ASCII: Windows PowerShell 5.1
# lee un .ps1 sin BOM como ANSI.
#
# Get-ToolchainPython -Scripts <carpeta scripts> devuelve un array: el ejecutable de un
# Python 3.8+ y, si hace falta, sus argumentos previos (p. ej. @('py', '-3')).
# Sin Python, descarga uv (fijado en pins.json, con SHA256), instala Python en .tools\python
# y devuelve ese. SDC_FORCE_UV=1 se salta la busqueda (prueba la ruta sin Python en CI).

function Test-Python([string]$exe, [string[]]$extra) {
    try {
        & $exe @extra -c 'import sys; sys.exit(sys.version_info < (3, 8))' *> $null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Get-ToolchainPython([string]$Scripts) {
    $Root = Split-Path -Parent $Scripts
    $Tools = Join-Path $Root '.tools'

    $candidates = if ($env:SDC_FORCE_UV) { @() } else { @(@('py', '-3'), @('python'), @('python3')) }
    foreach ($candidate in $candidates) {
        $exe = $candidate[0]
        $extra = @($candidate | Select-Object -Skip 1)
        if ((Get-Command $exe -ErrorAction SilentlyContinue) -and (Test-Python $exe $extra)) {
            return (@($exe) + $extra)
        }
    }

    $pins = Get-Content -Raw -Encoding UTF8 (Join-Path $Scripts 'pins.json') | ConvertFrom-Json
    $asset = $pins.uv.assets.'windows-x64'
    $tmp = Join-Path $Tools 'tmp'
    $bin = Join-Path $Tools 'bin'
    $pyDir = Join-Path $Tools 'python'
    $uvExe = Join-Path $bin 'uv.exe'
    New-Item -ItemType Directory -Force -Path $bin, $pyDir | Out-Null

    # uv ya instalado con la version fijada: no se vuelve a descargar.
    $uvReady = $false
    if (Test-Path $uvExe) {
        $previous = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try { $uvReady = ((& $uvExe --version 2>$null) -match [regex]::Escape($pins.uv.version)) } finally { $ErrorActionPreference = $previous }
    }
    if (-not $uvReady) {
        New-Item -ItemType Directory -Force -Path $tmp | Out-Null
        $zip = Join-Path $tmp 'uv.zip'
        Write-Host "No hay Python 3.8+. Descargando uv $($pins.uv.version)..."
        Invoke-WebRequest -UseBasicParsing -Uri $asset.url -OutFile $zip
        $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash.ToLower()
        if ($actual -ne $asset.sha256) {
            Remove-Item -Force $zip
            throw "SHA256 no coincide para uv: esperado $($asset.sha256), obtenido $actual"
        }
        Expand-Archive -LiteralPath $zip -DestinationPath (Join-Path $tmp 'uv') -Force
        $uv = Get-ChildItem -Recurse -Filter 'uv.exe' (Join-Path $tmp 'uv') | Select-Object -First 1
        Copy-Item -Force $uv.FullName $uvExe
        Remove-Item -Recurse -Force $tmp
    }

    $env:UV_PYTHON_INSTALL_DIR = $pyDir
    $env:UV_PYTHON_PREFERENCE = 'only-managed'
    # Se busca desde .tools (sin .venv) y solo vale un Python que viva dentro de .tools\python.
    function Find-ToolsPython {
        Push-Location $Tools
        # Windows PowerShell 5.1 trata el stderr de un .exe como error terminante con 'Stop'.
        $previous = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try {
            $path = & $uvExe python find --no-project $pins.python 2>$null
            if ($LASTEXITCODE -eq 0 -and $path -and $path.StartsWith($pyDir, [StringComparison]::OrdinalIgnoreCase)) { return $path }
            return $null
        } finally {
            $ErrorActionPreference = $previous
            Pop-Location
        }
    }
    $found = Find-ToolsPython
    if (-not $found) {
        & $uvExe python install --no-registry --no-bin $pins.python
        if ($LASTEXITCODE -ne 0) { throw 'uv no pudo instalar Python.' }
        $found = Find-ToolsPython
    }
    if (-not $found) { throw 'No se encontro el Python instalado.' }
    Remove-Item Env:UV_PYTHON_PREFERENCE -ErrorAction SilentlyContinue
    return @($found)
}
