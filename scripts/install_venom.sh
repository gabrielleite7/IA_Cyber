#!/usr/bin/env bash
# ============================================================================
# VENOM AI — instalador para Kali Linux
#
# Idempotente. Prepara dependencias, configuracao, integracao de shell, vault
# Obsidian e o arquivo .env. NAO instala segredos: a chave NVIDIA fica no .env
# que voce preenche.
#
# Uso:  bash scripts/install_venom.sh
# ============================================================================
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

log()  { printf '\033[1;32m[VENOM]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[VENOM]\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31m[VENOM]\033[0m %s\n' "$*" >&2; exit 1; }

# ---- 1. Pre-requisitos ------------------------------------------------------
log "Verificando pre-requisitos…"
command -v python3 >/dev/null || die "python3 nao encontrado. Instale: sudo apt install python3"
PYV="$(python3 -c 'import sys;print("%d.%d"%sys.version_info[:2])')"
log "Python $PYV encontrado."

if ! command -v uv >/dev/null 2>&1; then
  warn "'uv' nao encontrado. Instalando (astral.sh)…"
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
fi
command -v uv >/dev/null || die "Falha ao instalar 'uv'. Instale manualmente: https://docs.astral.sh/uv/"

if ! command -v node >/dev/null 2>&1; then
  warn "Node.js nao encontrado — o desktop/frontend precisa de Node 22+ (sudo apt install nodejs npm)."
fi

# ---- 2. Dependencias Python -------------------------------------------------
log "Sincronizando dependencias com uv (pode demorar na primeira vez)…"
uv sync --extra server || uv sync || warn "uv sync parcial — revise as dependencias opcionais."

# ---- 2b. Controle de tela/mouse no Linux ("JARVIS") -------------------------
# Opcional: so faz sentido numa sessao grafica (X11). Instala libs Python e,
# se houver apt + sudo, os pacotes de sistema (OCR/screenshot/input).
if [ "$(uname -s)" = "Linux" ]; then
  log "Instalando extras de controle de tela (mss/pyautogui/pytesseract)…"
  uv sync --extra control 2>/dev/null || warn "Extra 'control' parcial — veja docs/CONTROLE_LINUX.md."
  if command -v apt-get >/dev/null 2>&1; then
    log "Instalando pacotes de sistema para controle (tesseract/scrot/xdotool)…"
    sudo apt-get install -y tesseract-ocr tesseract-ocr-por scrot xdotool 2>/dev/null \
      || warn "Instale manualmente: sudo apt install tesseract-ocr tesseract-ocr-por scrot xdotool"
  fi
fi

# ---- 3. Configuracao (~/.openjarvis/config.toml) ---------------------------
CONFIG_DIR="${OPENJARVIS_HOME:-$HOME/.openjarvis}"
mkdir -p "$CONFIG_DIR"
chmod 700 "$CONFIG_DIR" || true
if [ ! -f "$CONFIG_DIR/config.toml" ]; then
  cp "$REPO_ROOT/configs/venom/config.toml" "$CONFIG_DIR/config.toml"
  log "Perfil VENOM instalado em $CONFIG_DIR/config.toml"
else
  warn "Config ja existe em $CONFIG_DIR/config.toml — mantido. (Referencia: configs/venom/config.toml)"
fi

# Persona VENOM (pt-BR)
mkdir -p "$CONFIG_DIR/personas/venom"
cp "$REPO_ROOT/configs/ultron/prompts/personas/venom.md" "$CONFIG_DIR/personas/venom/SOUL.md" 2>/dev/null || true

# ---- 4. .env ----------------------------------------------------------------
if [ ! -f "$REPO_ROOT/.env" ]; then
  cp "$REPO_ROOT/.env.example" "$REPO_ROOT/.env"
  warn "Criado .env a partir do exemplo. EDITE e defina NIM_API_KEY/NVIDIA_API_KEY com sua chave nvapi-…"
else
  log ".env ja existe — mantido."
fi

# ---- 5. Integracao de shell (observador de terminal) ------------------------
BASHRC="$HOME/.bashrc"
if ! grep -q "VENOM shell integration" "$BASHRC" 2>/dev/null; then
  log "Instalando integracao de shell do observador em $BASHRC…"
  PYTHONPATH="$REPO_ROOT/src" python3 -c \
    "from ultron.venom.kali.observer import BASH_INTEGRATION; print(BASH_INTEGRATION)" >> "$BASHRC"
  log "Integracao instalada. Abra um novo terminal (ou 'source ~/.bashrc') para ativar."
else
  log "Integracao de shell ja presente em $BASHRC."
fi

# ---- 6. Vault Obsidian ------------------------------------------------------
VAULT="${VENOM_OBSIDIAN_VAULT:-$REPO_ROOT/VENOM-KNOWLEDGE}"
log "Criando estrutura do vault Obsidian em $VAULT…"
for d in 00-PERFIL 01-CYBERSECURITY 02-PENTEST 03-RED-TEAM 04-BLUE-TEAM \
         05-TOOLS 06-LABS 07-REPORTS 08-LEARNING-PROGRESS 09-INTELLIGENCE; do
  mkdir -p "$VAULT/$d"
  [ -f "$VAULT/$d/_index.md" ] || printf '# %s\n' "$d" > "$VAULT/$d/_index.md"
done

# ---- 7. Diagnostico ---------------------------------------------------------
log "Instalacao concluida. Rodando diagnostico…"
uv run ultron doctor || warn "'ultron doctor' reportou avisos — revise acima."

cat <<'EOF'

============================================================
VENOM AI instalado.
Proximos passos:
  1) Edite .env e defina NIM_API_KEY / NVIDIA_API_KEY (chave nvapi-…).
  2) Abra um novo terminal para ativar o observador de shell.
  3) Inicie:  bash scripts/start_venom.sh
============================================================
EOF
