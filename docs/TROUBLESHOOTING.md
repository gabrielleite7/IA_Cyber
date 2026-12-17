# VENOM AI — Solucao de problemas

## Instalacao

**`uv: command not found`**
O instalador tenta instalar o `uv`. Se falhar: `curl -LsSf https://astral.sh/uv/install.sh | sh` e reabra o terminal.

**`uv sync` falha em alguma dependencia opcional**
A base do OpenUltron tem extras pesados (ML/voz). O instalador tenta `--extra server` e cai para o conjunto minimo. Instale extras sob demanda: `uv sync --extra <nome>`.

**Node.js ausente**
O desktop/frontend precisa de Node 22+: `sudo apt install nodejs npm` (ou nvm).

## Motor de IA (Nemotron)

**O VENOM nao responde / erro de autenticacao**
- Confira `NIM_API_KEY` e `NVIDIA_API_KEY` no `.env` (mesma chave `nvapi-…`).
- Teste a chave: a conta NVIDIA precisa de acesso ao modelo em `[intelligence] default_model`.
- Veja `uv run ultron doctor`.

**Timeout / rede**
- Confirme acesso a `https://integrate.api.nvidia.com`. Se usar NIM self-hosted, ajuste `NIM_HOST`.
- O motor trata 502/503/504 como indisponibilidade e aplica retry.

**Modelo inexistente (404)**
- Ajuste `default_model` em `~/.openjarvis/config.toml` para um modelo Nemotron disponivel na sua conta.

## Voz (pt-BR)

**Ele responde em ingles / transcreve mal**
- Defina `[speech] language = "pt"` no config.
- O wake word padrao ainda e "Ultron" (modelo openWakeWord); "Venom" exige treinar um modelo proprio (follow-up). Ate la, use o wake word atual ou o modo texto/push-to-talk.
- O STT de wake usa `tiny.en` (ingles) em `ultron_desktop.py`; para pt-BR troque por um modelo multilingue (ex.: `small`).

**Sem microfone / sem audio**
- Verifique `arecord -l` e permissoes do usuario no grupo `audio`.

## Terminal / observador

**O VENOM nao "ve" meus comandos**
- A integracao de shell precisa estar no `~/.bashrc` (o instalador adiciona o bloco "VENOM shell integration"). Abra um **novo** terminal ou `source ~/.bashrc`.
- Shells que nao sejam bash ainda nao emitem os marcadores.

**Um comando foi bloqueado**
- Comportamento esperado para acoes destrutivas/que mudam estado. Confirme explicitamente quando for seguro, ou ajuste a allowlist. Veja `docs/SEGURANCA.md`.

## Esfera 3D

**Nao renderiza / lenta**
- Exige WebGL. Em VM sem aceleracao, reduza a qualidade/FPS nas configuracoes do desktop. Confira o console do navegador/webview.

## Memoria

**Supabase nao conecta**
- Sem `SUPABASE_URL`/`SUPABASE_SERVICE_KEY`, o VENOM usa armazenamento local — isso e esperado, nao um erro.

## Diagnostico geral
```bash
uv run ultron doctor
uv run ultron status
PYTHONPATH=src python -m pytest tests/venom/ -q
```
