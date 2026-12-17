# Empacota o backend Python da edição Windows como um único .exe via PyInstaller.
#
# Chamado pelo workflow venom-windows-build. Gera:
#   apps/venom-windows/dist-backend/venom-backend.exe
#
# Esse .exe é copiado para o bundle NSIS como "sidecar" do Tauri.

$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Resolve-Path (Join-Path $here "..\..\..")
$app  = Join-Path $root "apps\venom-windows"
$req  = Join-Path $app  "requirements-backend.txt"
$pkg  = Join-Path $root "src\venom_windows"
$ultronPkg = Join-Path $root "src\ultron\venom\models"

Push-Location $app
try {
    python -m venv .venv-backend
    & .\.venv-backend\Scripts\python.exe -m pip install --upgrade pip
    & .\.venv-backend\Scripts\python.exe -m pip install -r $req pyinstaller

    # Entry point wrapper.
    $entry = Join-Path $app "scripts\backend_entry.py"
    New-Item -ItemType Directory -Force -Path (Split-Path $entry) | Out-Null
    @"
import os, sys
sys.path.insert(0, r'$root' + '/src')
from venom_windows.server import main
if __name__ == '__main__':
    main()
"@ | Set-Content -Encoding utf8 $entry

    & .\.venv-backend\Scripts\pyinstaller.exe `
        --onefile `
        --noconfirm `
        --name venom-backend `
        --distpath dist-backend `
        --workpath build-backend `
        --specpath build-backend `
        --add-data "$pkg;venom_windows" `
        --collect-submodules venom_windows `
        $entry

    Write-Host "backend built:" (Resolve-Path "dist-backend\venom-backend.exe")
}
finally {
    Pop-Location
}
