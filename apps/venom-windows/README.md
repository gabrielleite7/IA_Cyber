# VENOM AI — Windows Edition

Aplicação desktop para Windows, construída em Tauri 2 + React 18 + Three.js, com
um backend Python 3.11 (FastAPI) empacotado como *sidecar*. A inteligência
compartilhada vem do pacote `ultron.venom` (roteador Nemotron Ultra/Super, VCOS,
VENOM CODE, frontier) — módulos específicos do Kali Linux não são importados.

O produto final é um instalador `VENOM-AI-Setup.exe` gerado pelo workflow
`venom-windows-build` (runner `windows-latest`), sem dependência de serviços
pagos novos.

## Estrutura

```
apps/venom-windows/
├── index.html
├── package.json              # Vite + React 18 + three + Tauri CLI 2
├── vite.config.ts
├── tsconfig.json
├── requirements-backend.txt  # FastAPI + uvicorn + pywin32 (opc.)
├── scripts/
│   └── build_backend.ps1     # Empacota o backend via PyInstaller
└── src-tauri/
    ├── Cargo.toml
    ├── tauri.conf.json       # Janela transparente, always-on-top, NSIS
    ├── build.rs
    ├── capabilities/default.json
    ├── icons/                # ícones gerados automaticamente
    └── src/main.rs           # Shell Rust + sidecar spawn do backend
```

O pacote Python da edição Windows vive em `src/venom_windows/`:

| módulo              | responsabilidade                                               |
| ------------------- | -------------------------------------------------------------- |
| `config.py`         | diretórios `%LOCALAPPDATA%\VENOM-AI`, preferências UI/voz      |
| `credentials.py`    | Windows Credential Manager (pywin32); fallback file-based      |
| `storage.py`        | SQLite — 5 camadas (episódica/semântica/procedural/perfil/wm)  |
| `broker.py`         | Windows Execution Broker (allow-list, risco, aprovação, audit) |
| `context.py`        | Janela ativa, system health, denylist de privacidade           |
| `voice.py`          | Contratos STT/TTS/VAD/wake + adapter em memória para testes    |
| `orchestrator.py`   | Façade chat + memória + broker + estado emocional              |
| `server.py`         | FastAPI em `127.0.0.1:8787` consumido pela UI Tauri            |

## Dev local (em máquina Windows)

```powershell
# backend
python -m venv .venv
.\.venv\Scripts\pip install -r apps\venom-windows\requirements-backend.txt
.\.venv\Scripts\python -m venom_windows.server --port 8787

# frontend (outro terminal)
cd apps\venom-windows
pnpm install
pnpm tauri:dev
```

## Build do instalador (CI)

Empurrar para `main` ou qualquer `claude/venom-windows-*` dispara o workflow
`venom-windows-build`. Ele:

1. Roda os testes `tests/venom_windows/` em `ubuntu-latest` (stdlib-only).
2. No runner `windows-latest`:
   - instala Python 3.11, Node 20 (pnpm), Rust stable msvc;
   - empacota o backend como `venom-backend.exe` via PyInstaller;
   - coloca o sidecar em `src-tauri/binaries/venom-backend-x86_64-pc-windows-msvc.exe`;
   - roda `pnpm tauri build` com bundler NSIS;
   - renomeia o artefato para `VENOM-AI-Setup.exe`;
   - publica como artifact do workflow (retention 30d).
3. Executa um smoke test GET `/venom/health` contra o backend empacotado.

## Segurança

- A chave da NVIDIA Nemotron é gravada pelo endpoint `POST /venom/secret`
  dentro do Windows Credential Manager (DPAPI); nunca em arquivos de configuração.
- `config.json` é verificado por teste para não conter palavras `api_key`,
  `secret` ou `token`.
- O broker rejeita por default qualquer ação sensível ou destrutiva, exigindo
  callback de aprovação explícita.
- A detecção de janela ativa respeita uma denylist (gerenciadores de senha,
  apps bancários) e mascara `password:`, `token:`, `api_key:` no título.

## O que NÃO entra na edição Windows

Os módulos abaixo pertencem à edição Kali e **não** são importados aqui:

- `ultron.venom.kali.*` (observação PTY, broker Linux, ferramentas ofensivas)
- `ultron.venom.agents.*` (pentest/red team/blue team/SOC)
- Pollers de threat intelligence e workflows de ataque
- Controle de desktop Linux (`venom.control`)

A separação é por arquitetura e configuração: o código permanece no repositório,
mas o orquestrador Windows só instancia o roteador Nemotron, VCOS, memória,
VENOM CODE e módulos orgânicos genéricos.
