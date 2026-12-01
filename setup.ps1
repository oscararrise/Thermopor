$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (!(Test-Path ".venv\Scripts\python.exe")) {
    py -3.12 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw "Instale Python 3.12 y vuelva a ejecutar." }
}
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw "No se instalaron las dependencias." }
if (Get-Command npm.cmd -ErrorAction SilentlyContinue) {
    npm.cmd install
    if ($LASTEXITCODE -eq 0) { npm.cmd run build }
    if ($LASTEXITCODE -ne 0) { Write-Warning "Frontend opcional no compilado; se conserva el CSS base." }
} else { Write-Warning "Node.js no instalado; gráficos usan vista alternativa." }
& $python manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { throw "Error de migración." }
& $python manage.py check
if ($LASTEXITCODE -ne 0) { throw "Error de configuración." }
& $python manage.py seed_demo
if ($LASTEXITCODE -ne 0) { throw "Error al inicializar catálogos." }
Write-Host "Instalación local completada. Cree un usuario con:"
Write-Host ".\.venv\Scripts\python.exe manage.py createsuperuser"
Write-Host "Ejecute .\run.ps1 para abrir el servidor."
