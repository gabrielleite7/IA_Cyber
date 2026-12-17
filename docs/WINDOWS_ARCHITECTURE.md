# VENOM AI — Windows Edition — Arquitetura

Este documento descreve a arquitetura da edição Windows do VENOM AI
introduzida por `claude/venom-windows`. A edição Kali (branch `main` original)
não é alterada.

## Visão geral

```
┌─────────────────────────────────────────┐
│              Tauri 2 shell (Rust)       │
│  - janela transparente, always-on-top   │
│  - spawn do backend sidecar             │
│  - IPC com o Python via localhost HTTP  │
└──────────────────┬──────────────────────┘
                   │  http 127.0.0.1:8787
┌──────────────────▼──────────────────────┐
│  Backend Python (FastAPI, uvicorn)      │
│  src/venom_windows/server.py            │
│    ├── /venom/health                    │
│    ├── /venom/chat                      │
│    ├── /venom/health/system             │
│    ├── /venom/action                    │
│    ├── /venom/prefs                     │
│    └── /venom/secret                    │
└─┬──────────┬──────────┬──────────┬──────┘
  │          │          │          │
  ▼          ▼          ▼          ▼
Orchestr.  Broker    LocalMem   Context
(chat +   (allow-    (SQLite)   (janela
estado)   list,                   ativa,
          audit)                  health)
                   │
                   ▼
            Secret store
            (Credential
             Manager/DPAPI)
                   │
                   ▼
        ultron.venom.models.ModelRouter
        (NVIDIA Nemotron Ultra/Super)
```

## Separação com a edição Kali

A edição Windows NÃO importa:

- `ultron.venom.kali.*`
- `ultron.venom.agents.*` (pentest/red/blue team/SOC)
- `ultron.venom.control.*` (desktop Linux)
- Pollers de threat intelligence

Reutiliza apenas os módulos *genéricos*:

- `ultron.venom.models` — roteador Nemotron
- `ultron.venom.vcos` — opcional, usado em tasks longas
- `ultron.venom.code` — VENOM CODE engine (projetos, git, debugger)
- `ultron.venom.frontier` — ReasoningOrchestrator / Planner / SelfReflector

## Camadas de memória

Persistência local em SQLite (`%LOCALAPPDATA%\VENOM-AI\memory\venom.db`):

| camada     | tabela      | uso                                  |
| ---------- | ----------- | ------------------------------------ |
| episódica  | `episodic`  | histórico de conversas por sessão    |
| semântica  | `semantic`  | fatos aprendidos (+ embeddings)      |
| procedural | `procedural`| skills reutilizáveis                 |
| perfil     | `profile`   | preferências do usuário              |
| working    | `working`   | estado efêmero da sessão atual       |

Supabase continua **opcional**. Quando configurado, a mesma orquestração
replica episódicas/semânticas — a aplicação funciona offline-first.

## Windows Execution Broker

Pipeline obrigatório:

1. **Resolve** → allow-list (`WindowsActionRegistry`); ação desconhecida ⇒ DENY.
2. **Valida** → `arg_validator` por ação; metacaracteres de shell rejeitados.
3. **Sandbox** → ações DEVELOP que tocam caminho precisam ficar dentro de
   `%LOCALAPPDATA%\VENOM-AI\projects`.
4. **Aprovação** → ações SENSITIVE/DESTRUCTIVE passam pelo callback do usuário
   (default `deny_all_approvals`).
5. **Executa** → `subprocess.run(argv, shell=False, timeout=…)`.
6. **Audita** → JSONL append-only em `logs\audit.jsonl`.

## Instalador

Gerado pelo workflow `venom-windows-build` (runner `windows-latest`):

- Build do frontend React/Vite → `apps/venom-windows/dist/`.
- PyInstaller empacota o backend como `venom-backend.exe` (single-file).
- Tauri bundler NSIS consome o sidecar e produz
  `src-tauri\target\x86_64-pc-windows-msvc\release\bundle\nsis\VENOM-AI-Setup.exe`.
- Smoke test `GET /venom/health` contra o backend empacotado.

O instalador cria entrada no menu Iniciar, atalho na área de trabalho e
permite escolher entre instalação por-máquina ou por-usuário (padrão NSIS).

Modelos locais de voz (faster-whisper, Piper, Silero VAD, openWakeWord)
NÃO são embarcados no `.exe` — a aplicação baixa-os sob demanda na primeira
ativação da voz, ou segue em **modo texto** se o usuário recusar o download.

## Segurança

| superfície                          | mitigação                                          |
| ----------------------------------- | -------------------------------------------------- |
| chave Nemotron                      | `win32cred` (DPAPI); fallback XOR+scrypt file-based |
| exec. arbitrário                    | broker allow-list; validação de args; audit JSONL  |
| janela ativa                        | denylist (keepass, 1password, bancos, …)           |
| títulos com senha/token/api_key     | masked no `_redact_title`                          |
| CSP                                 | `connect-src` só localhost:8787                    |
| Tauri capabilities                  | `shell:allow-execute` restrito ao sidecar nomeado  |
| atualizações                        | reservado para fase posterior; não altera dados    |

## Critérios de aceitação

Alinhados ao prompt mestre (seção 17). O que esta PR entrega:

- [x] Pacote Python Windows isolado, com testes stdlib-only (42 passando).
- [x] Scaffold Tauri+React+Three.js com orb reativo e Symbiotic Island.
- [x] Broker, sandbox, audit log e aprovação explícita implementados.
- [x] Workflow CI `venom-windows-build` que **gera** o `VENOM-AI-Setup.exe`
      no runner `windows-latest` do GitHub Actions.
- [ ] Executar o `.exe` em um Windows limpo e validar fluxo de primeira
      inicialização — depende de artefato publicado + VM Windows. Esta
      parte fica pendente de execução pelo Gabriel após o merge do PR.
