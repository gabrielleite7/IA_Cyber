# Empacota o backend Python da edição Windows como um único .exe via PyInstaller.
#
# Chamado pelo workflow venom-windows-build. Gera:
#   apps/venom-windows/dist-backend/venom-backend.exe
#
# Esse .exe é copiado para o bundle NSIS como "sidecar" do Tauri.

$ErrorActionPreference = "Stop"

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = (Resolve-Path (Join-Path $here "..\..\..")).Path
$app  = (Resolve-Path (Join-Path $here "..")).Path
$req  = Join-Path $app  "requirements-backend.txt"
$srcRoot = Join-Path $root "src"
$pkgDir  = Join-Path $srcRoot "venom_windows"

Push-Location $app
try {
    python -m venv .venv-backend
    & .\.venv-backend\Scripts\python.exe -m pip install --upgrade pip
    & .\.venv-backend\Scripts\python.exe -m pip install -r $req pyinstaller

    # Entry point: NÃO manipula sys.path em runtime (isso quebra o resolver
    # de stdlib do PyInstaller). O --paths abaixo dá a resolução em build-time.
    $scriptsDir = Join-Path $app "scripts"
    New-Item -ItemType Directory -Force -Path $scriptsDir | Out-Null
    $entry = Join-Path $scriptsDir "backend_entry.py"
    @'
from venom_windows.server import main

if __name__ == "__main__":
    main()
'@ | Set-Content -Encoding utf8 $entry

    & .\.venv-backend\Scripts\pyinstaller.exe `
        --onefile `
        --noconfirm `
        --name venom-backend `
        --distpath dist-backend `
        --workpath build-backend `
        --specpath build-backend `
        --paths $srcRoot `
        --collect-submodules venom_windows `
        --hidden-import venom_windows `
        --hidden-import venom_windows.server `
        --hidden-import venom_windows.orchestrator `
        --hidden-import venom_windows.broker `
        --hidden-import venom_windows.storage `
        --hidden-import venom_windows.context `
        --hidden-import venom_windows.credentials `
        --hidden-import venom_windows.voice `
        --hidden-import venom_windows.config `
        $entry

    Write-Host "backend built:" (Resolve-Path "dist-backend\venom-backend.exe")
}
finally {
    Pop-Location
}
