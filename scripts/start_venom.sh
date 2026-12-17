#!/usr/bin/env bash
# ============================================================================
# VENOM AI — inicializacao (um comando)
#
# Carrega o .env e abre a interface. --gui (padrao) abre o desktop (orb + voz) e
# ja sobe o servidor embutido. --chat abre o modo texto (sobe o daemon antes).
#
# Uso:  bash scripts/start_venom.sh [--gui|--chat]
# ============================================================================
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

log()  { printf '\033[1;32m[VENOM]\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[VENOM]\033[0m %s\n' "$*" >&2; }

MODE="${1:---gui}"

# ---- .env -------------------------------------------------------------------
if [ -f .env ]; then
  set -a; . ./.env; set +a
else
  warn "Arquivo .env ausente. Rode 'bash scripts/install_venom.sh' primeiro."
fi

if [ -z "${NIM_API_KEY:-}" ] || [[ "${NIM_API_KEY:-}" == *COLOQUE_SUA_CHAVE* ]]; then
  warn "NIM_API_KEY nao configurada no .env — o motor Nemotron nao respondera ate voce preenche-la."
fi

# ---- interface --------------------------------------------------------------
case "$MODE" in
  --chat)
    log "Iniciando o servidor VENOM…"
    uv run ultron start || warn "Daemon ja em execucao ou falhou — veja 'ultron status'."
    log "Abrindo modo texto (pt-BR)…"
    exec uv run ultron chat
    ;;
  --gui|*)
    # 'ultron gui' sobe o servidor embutido e abre o desktop (orb + voz pt-BR).
    log "Abrindo o desktop VENOM (orb + voz)…"
    exec uv run ultron gui
    ;;
esac
