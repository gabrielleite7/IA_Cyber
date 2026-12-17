# VENOM AI — Arquitetura

## Visao geral

VENOM e modular e orientado a eventos. Reaproveita a maquinaria do OpenUltron
(motor de inferencia, voz, esfera 3D, servidor, agentes) e adiciona a camada de
ciberseguranca (`src/ultron/venom/`).

```
Entradas                 Interface                 Inteligencia
--------                 ---------                 ------------
Microfone (pt-BR) ─┐   ┌ Esfera 3D (Three.js) ┐   ┌ Orquestrador multi-agente
Terminal Kali ─────┼──►│ Desktop (Tauri)       │──►│ (pentest/red/blue/linux/
Texto/chat ────────┘   └ Servidor FastAPI/WS  ┘   │  rede/relatorio/coach)
                                                    │        │
                                                    ▼        ▼
                                          Motor NVIDIA    Execution Broker
                                          Nemotron (NIM)  (risco+confirma+audit)
                                                    │
                                        ┌───────────┴───────────┐
                                        ▼                       ▼
                                   Supabase (pgvector)     Vault Obsidian
```

## Componentes

### Motor de IA — NVIDIA Nemotron (NIM)
- `src/ultron/engine/nim.py` (base): cliente OpenAI-compativel para
  `integrate.api.nvidia.com`. Le `NIM_API_KEY`/`NIM_HOST`. Metodo `generate()`
  (sincrono) e `stream()` (async).
- Perfil VENOM seleciona o engine `nim` e o modelo Nemotron em
  `~/.openjarvis/config.toml` (`[engine] default="nim"`, `[intelligence] default_model=...`).
- `src/ultron/venom/integration.py`: adaptador `(system,user)->texto` com import
  tardio, usado pelo orquestrador. Falha com mensagem clara se o motor/chave
  estiverem ausentes (degradacao graciosa).

### Camada Kali (`src/ultron/venom/kali/`)
- **tools.py** — base de conhecimento (proposito, parametros, leitura da saida,
  limitacoes, classe de risco, proximos passos) para 15 ferramentas.
- **observer.py** — `ShellObserver` parseia marcadores OSC 133/633 emitidos pelo
  shell (ver `BASH_INTEGRATION`) e reconstroi o ciclo de vida do comando sem
  executar nada; `run_in_pty()` executa e captura um comando em PTY.
- **broker.py** — `classify()` rotula o comando (read-only/low/state-changing/
  network-active/destructive); `ExecutionBroker` aplica confirmacao, allowlist,
  timeout e auditoria (JSONL com segredos redigidos).
- **analysis.py** — transforma um comando observado em explicacao + diagnostico
  de erro + proximos passos (pt-BR), sem depender do modelo.

### Agentes (`src/ultron/venom/agents/`)
- `roles.py` — 8 especialistas com prompt pt-BR, categorias de ferramenta,
  teto de risco e palavras-chave. `route()` escolhe o especialista.
- `orchestrator.py` — injeta persona + prompt do agente e delega a geracao a uma
  `CompletionFn` (o motor Nemotron em producao; um stub nos testes).

### Relatorios (`src/ultron/venom/reports/`)
- `engine.py` — `Report`/`Finding`/`Severity` geram Markdown estruturado
  (sumario, escopo, metodologia, ferramentas, achados, referencias), separando
  **verificado** de **hipotese** e ordenando por severidade.

### Memoria
- **Supabase** (opcional): historico de conversas, perfis, labs, embeddings
  (pgvector), RLS. Sem credenciais, o sistema usa armazenamento local.
- **Obsidian**: vault local `VENOM-KNOWLEDGE/` com 10 secoes; o instalador cria
  a estrutura. Conhecimento, labs e relatorios em Markdown.

## Principios
- A camada VENOM depende so da stdlib → testavel sem o stack pesado.
- Integracao com a base por adaptadores (import tardio), nao por imports rigidos.
- Nenhuma execucao automatica de comando de IA; o broker e o ponto unico de gate.
- Segredos so em `.env`; logs/auditoria redigem chaves.
