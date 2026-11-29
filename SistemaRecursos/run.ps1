
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'

Push-Location $PSScriptRoot
$claveSolicitada = $false

try {
    $rutaEntorno = Join-Path $PSScriptRoot '..\.venv'
    $python = Join-Path $rutaEntorno 'Scripts\python.exe'
    $instalacionPendiente = Join-Path $rutaEntorno 'instalacion-pendiente'
    $entornoNuevo = -not (Test-Path -LiteralPath $python)

    if ($entornoNuevo -or (Test-Path -LiteralPath $instalacionPendiente)) {
        if ($entornoNuevo) {
            New-Item -ItemType Directory -Path $rutaEntorno -Force | Out-Null
            # Mantener la marca hasta completar la instalación permite reintentar.
            New-Item -ItemType File -Path $instalacionPendiente -Force | Out-Null

            if (Get-Command py -ErrorAction SilentlyContinue) {
                py -3 -m venv $rutaEntorno
            }
            else {
                python -m venv $rutaEntorno
            }

            if ($LASTEXITCODE -ne 0) {
                throw 'No se pudo crear el entorno virtual.'
            }
        }

        & $python -m pip install -r requirements.txt

        if ($LASTEXITCODE -ne 0) {
            throw 'No se pudieron instalar las dependencias.'
        }
        Remove-Item -LiteralPath $instalacionPendiente
    }

    # Configurar MySQL
    if (-not $env:DB_HOST) { $env:DB_HOST = '127.0.0.1' }
    if (-not $env:DB_PORT) { $env:DB_PORT = '3306' }
    if (-not $env:DB_USER) { $env:DB_USER = 'root' }
    if (-not $env:DB_NAME) { $env:DB_NAME = 'prestamos_escuela_pruebas' }

    if (-not (Test-Path Env:DB_PASSWORD)) {
        $clave = Read-Host 'Contrasena de MySQL' -AsSecureString
        $env:DB_PASSWORD = [Net.NetworkCredential]::new('', $clave).Password
        $claveSolicitada = $true
    }

    & $python app.py
    $codigoSalida = $LASTEXITCODE
}
finally {
    if ($claveSolicitada) {
        Remove-Item Env:DB_PASSWORD -ErrorAction SilentlyContinue
    }
    Pop-Location
}

exit $codigoSalida
