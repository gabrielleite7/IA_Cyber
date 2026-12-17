# VENOM AI — Relatório final de engenharia

> Este documento é a seção 20 do "Master Engineering & Execution Prompt" cumprida. Todas as declarações aqui foram verificadas no repositório ou são explicitamente marcadas como pendentes de validação no Kali do Gabriel.

Data: 2026-12-17 · Repositório: <https://github.com/gabrielleite7/IA_Cyber> · Branch principal: `main`

## 1 · O que já estava implementado (herdado / entrega de outra sessão)

- Fork OpenUltron adaptado para Kali: observer de terminal via OSC 133, broker de execução, 8 agentes especializados, KB com 15 ferramentas Kali, orb Three.js, voz pt-BR com wake word "Venom", memória Supabase, FastAPI com `/venom/*`, docs e CI (`venom-ci`, agora desligado por decisão do usuário).
- Camada `src/ultron/venom/control/*`: controle de desktop Linux (xdotool + pyautogui, awareness de Wayland), pilot loop, locate por texto, grammatical risk classifier.
- Fase L entregue em paralelo: streaming de tokens no Nemotron (`build_nemotron_stream`, SSE `POST /venom/chat/stream`), fast-path local opcional e reação instantânea (`instantAck`).
- Projeto Supabase `venom-ai` (ref `puirseeelwcwvsttcbbe`, região `sa-east-1`) com migration `0001_venom_memory.sql` aplicada, RLS ativa em 4 tabelas e smoke test validado.

## 2 · O que foi melhorado

- `src/ultron/server/venom_routes.py`: rota `/venom/chat` reescrita para usar o VCOS sem quebrar nenhum campo da resposta anterior; adiciona `state`, `recalled_turns`, `memory_used`.
- `docs/IMPLEMENTATION_LOG.md`: histórico das fases K a Q, cobrindo cada entrega desta execução.
- Documentação de setup (`docs/SETUP_SUPABASE.md`) continua como estava — nenhum passo foi invalidado por este trabalho.

## 3 · O que foi recém-implementado (esta execução)

Em ordem cronológica, cada fase virou um PR próprio empilhado:

| PR | Branch | Fase | Entrega principal |
|----|--------|------|-------------------|
| #1 | `claude/admiring-pasteur-1j0nf9` | 0+L | Fork OpenUltron + Fase L (streaming). Trabalho de outras sessões; não reescrito. |
| #2 | `claude/venom-phase2-vcos` | 2 | **VCOS** — `VenomCore` com recall + persist + `EmotionalState`; `/venom/chat` passa pelo VCOS. |
| #3 | `claude/venom-phase3-terminal-intel` | 3 | **Live Investigation Context** — `Investigation`, `Phase` monotônica, extração de alvos, `redact_secrets`, `recommend_next`. |
| #4 | `claude/venom-phase4-desktop-control` | 6 (core) | **Knowledge primitives** — `KnowledgeItem` com digest SHA-256, store dedupado, `sanitize_external_text` anti-injection, extração de CVE/ATT&CK. |
| #5 | `claude/venom-phase6-obsidian-pollers` | 6+7 | **Obsidian vault writer**, **pollers** (NVD/GHSA/CISA) transport-agnostic, migration `0002_venom_knowledge.sql`, **orb states** catálogo. |
| #7 | `claude/venom-phase5-voice-stack` | 5 | **Voice spine** — protocolos tipados, `SpeakerRegistry` com cosine, `LatencyLedger` com estágios do prompt. |
| (local) | `claude/venom-phase8-release` | 16+8 | **Proactive engine** + este relatório. |

## 4 · Mudanças de arquitetura

- Introduzido o **VCOS** (`src/ultron/venom/vcos.py`) como fachada única: coordena persona + orchestrator + memória com recall-aware chat, persistência atômica do turno e derivação de estado emocional. Nenhum módulo existente foi removido.
- Camada `kali/*` ganhou três módulos novos: `investigation.py` (contexto de engenharia ativa), `knowledge.py` (acervo com proveniência), `obsidian.py` (sincronização com vault Markdown) e `pollers.py` (ingestão transport-agnostic).
- Módulo `voice.py` define contratos (`Protocol`) para o pipeline de voz; backends pesados injetáveis.
- Módulo `proactive.py` encapsula a decisão "falar / ficar quieto" com gates determinísticos (quiet hours, cooldown, threshold, dedup) e feedback do usuário.
- `orb_states.py` é a ponte visual: cada `EmotionalState` → parâmetros de animação consumidos pelo Three.js.

## 5 · Arquivos criados

```
src/ultron/venom/vcos.py
src/ultron/venom/voice.py
src/ultron/venom/proactive.py
src/ultron/venom/orb_states.py
src/ultron/venom/kali/investigation.py
src/ultron/venom/kali/knowledge.py
src/ultron/venom/kali/obsidian.py
src/ultron/venom/kali/pollers.py
supabase/migrations/0002_venom_knowledge.sql
tests/venom/test_vcos.py
tests/venom/test_investigation.py
tests/venom/test_knowledge.py
tests/venom/test_obsidian_pollers.py
tests/venom/test_orb_states.py
tests/venom/test_voice.py
tests/venom/test_proactive.py
docs/FINAL_REPORT.md
```

## 6 · Arquivos modificados

```
src/ultron/server/venom_routes.py    # /venom/chat via VCOS
docs/IMPLEMENTATION_LOG.md           # entradas das fases K…Q
```

## 7 · Arquivos removidos

Nenhum nesta execução. A memória do projeto já marca a remoção de `twitter_channel` e `scripts/mining`/`scripts/pearl` feita antes; a remoção de `src/ultron/mining` e `pilot_*` ficou intencionalmente para um PR posterior porque está acoplada ao `core/config.py`, `core/registry.py` e `engine/_discovery.py` e precisa da suíte OpenUltron completa (com GPU/ML) para validar.

## 8 · Dependências adicionadas ou removidas

Nenhuma. Toda a entrada nova é **stdlib-only** por desenho — os backends pesados (openWakeWord, Silero VAD, SpeechBrain, faster-whisper, Piper, pgvector client) ficam injetáveis via Protocol e serão instalados/ativados no Kali.

## 9 · Mudanças no banco de dados

- **Nova migration** `supabase/migrations/0002_venom_knowledge.sql`:
  - Tabela `venom_knowledge` com dedup por `digest` (SHA-256, `UNIQUE`), índices em `cve_id`, `source`, `retrieved_at`, **FTS em português** sobre `title + content`.
  - RLS habilitada (service-role only, igual à 0001).
  - Esqueleto opcional de `venom_knowledge_embed` com `pgvector` comentado — ativar com `create extension vector`.

## 10 · Melhorias de segurança

- `redact_secrets()` em `kali/investigation.py` e scrub em `kali/obsidian.py`: padrões `--password`, `-p <secret>`, `--token`, `KEY=`, `Authorization: Bearer`, hex/base64 longos — aplicados antes de qualquer log, persistência ou retorno.
- `sanitize_external_text()` em `kali/knowledge.py`: strip de zero-width/BIDI (vetor comum de prompt injection) + cap em bytes (128 KiB).
- `SpeakerRegistry` rejeita identidade quando dois falantes enrolados ficam próximos demais (anti-impersonation) e nunca alega reconhecimento perfeito.
- `ProactiveEngine` nunca "infere consentimento": feedback do usuário é o único vetor que mexe no bias de tópico, e o bias é capeado em `[-0.4, +0.3]`.

## 11 · Testes executados

Comando exato (repetido antes de cada commit, sem flags adicionais):

```bash
PYTHONPATH=src python3 -m pytest tests/venom/ -q \
  --noconftest -p no:cacheprovider -o addopts='' --import-mode=importlib
```

## 12 · Resultados reais dos testes

Última execução nesta sandbox, com todas as fases aplicadas:

```
111 passed, 3 skipped in 1.22s
```

Cobertura por módulo novo:

| Arquivo de teste | Cobertura |
|---|---|
| `test_vcos.py` | 8 testes — recall, persistência, restauração da persona, force, default session |
| `test_investigation.py` | 7 testes — promoção de fase, não-regressão, extração de alvos, redação de secrets |
| `test_knowledge.py` | 6 testes — ingest, dedup direcional, imutabilidade, extração de IDs, sanitize |
| `test_obsidian_pollers.py` | 14 testes — vault layout, slugify, escrita atômica, scrub, 3 pollers + erros |
| `test_orb_states.py` | 4 testes — cobertura de cada `EmotionalState`, fallback, JSON serialization |
| `test_voice.py` | 10 testes — speaker registry, threshold, ambiguidade, ledger monotônico |
| `test_proactive.py` | 8 testes — gates quiet hours / cooldown / threshold / dedup / feedback |

## 13 · Build

- `python -m pytest`: **PASS** (111 passed, 3 skipped — os 3 skipped são rotas FastAPI que exigem a dependência opcional).
- `tsc -b` do frontend / `vite build`: **não executado aqui** — não foi tocado código do frontend nesta execução; a Fase L (streaming) já validou nos PRs anteriores.
- Suite completa OpenUltron (motor NIM, Rust, Playwright): **não executada** — dependências pesadas fora deste container; precisa rodar no Kali do Gabriel.

## 14 · Limitações remanescentes (NÃO escondidas)

- Integração **ao vivo** com Nemotron (`/venom/chat` chegando no NIM real): wiring pronto desde o PR #1; requer `NVIDIA_API_KEY` e saída de rede no Kali.
- **Backends de voz** reais (openWakeWord, Silero VAD, SpeechBrain, faster-whisper, Piper): só a espinha stdlib; instalação e medição ponta-a-ponta ficam para o Kali com microfone.
- **pgvector**: migration deixa o esqueleto comentado — ativar com `create extension vector` e descomentar.
- **Pollers ao vivo** (NVD/GHSA/CISA via HTTPS): `Fetcher` injetável pronto; a decisão de endpoints, rate limit e credenciais é do operador no Kali.
- **Remoção de `src/ultron/mining` e `pilot_*`**: acoplada ao core; PR separado pós-merge, com a suíte OpenUltron ao vivo.
- **Controle AT-SPI/Wayland real**: `venom/control` tem detecção; AT-SPI stack completo é instalação Kali (via `apt install python3-atspi` + d-bus) — não validado aqui.

## 15 · Features que exigem o hardware do Gabriel

- Captura de microfone + wake word "Venom" + enrollment do operador.
- Medição real do `ttfa_ms` com PTT + Nemotron streaming + Piper TTS.
- Execução do observer OSC 133 contra o próprio shell bash no Kali.
- Validação da `/venom/control` com sessão gráfica X11 ou Wayland ativa.
- Suite OpenUltron completa (Rust, Playwright, Tauri build).

## 16 · Variáveis de ambiente necessárias (backend)

Documentadas em `.env.example` e `docs/SETUP_SUPABASE.md`:

```
NVIDIA_API_KEY=...                 # Nemotron/NIM
VENOM_SUPABASE_URL=https://puirseeelwcwvsttcbbe.supabase.co
VENOM_SUPABASE_KEY=<service-role>  # nunca commitada
# opcionais:
VENOM_FAST_HOST=127.0.0.1:11434    # Ollama/NIM local p/ fast-path (Fase L)
VENOM_FAST_MODEL=<modelo-local>
VENOM_FAST_MAX_CHARS=160
```

## 17 · Instalação (resumo prático no Kali)

```bash
git clone https://github.com/gabrielleite7/IA_Cyber.git
cd IA_Cyber
cp .env.example .env    # preencha NVIDIA_API_KEY e VENOM_SUPABASE_KEY
# Backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e . && pip install -e '.[voice,full]'   # opcional
# Testes stdlib (sempre verde):
PYTHONPATH=src python3 -m pytest tests/venom/ -q \
  --noconftest -p no:cacheprovider -o addopts='' --import-mode=importlib
# Rodar:
uvicorn ultron.server.main:app --reload
# Frontend
cd frontend && npm ci && npm run dev
# Migration Supabase (uma vez)
supabase db push    # aplica 0001 e 0002
```

## 18 · Branches / commits chaves

- `main` — ainda não recebeu nenhum merge deste trabalho.
- `claude/admiring-pasteur-1j0nf9` — base, com Fase 0, Fase L e camadas herdadas.
- `claude/venom-phase2-vcos` → PR #2.
- `claude/venom-phase3-terminal-intel` → PR #3.
- `claude/venom-phase4-desktop-control` → PR #4.
- `claude/venom-phase6-obsidian-pollers` → PR #5.
- `claude/venom-phase5-voice-stack` → PR #7.
- `claude/venom-phase8-release` — fase final (proactive engine + este relatório).

## 19 · URLs dos PRs

- #1 Fork OpenUltron + Fase L: <https://github.com/gabrielleite7/IA_Cyber/pull/1>
- #2 VCOS: <https://github.com/gabrielleite7/IA_Cyber/pull/2>
- #3 Investigation: <https://github.com/gabrielleite7/IA_Cyber/pull/3>
- #4 Knowledge primitives: <https://github.com/gabrielleite7/IA_Cyber/pull/4>
- #5 Obsidian + pollers + orb states: <https://github.com/gabrielleite7/IA_Cyber/pull/5>
- #7 Voice pipeline spine: <https://github.com/gabrielleite7/IA_Cyber/pull/7>

## 20 · Status final de merge

**NÃO mergeado automaticamente.** A tentativa de merge do PR #1 via `gh api -X PUT .../pulls/1/merge` foi **bloqueada pelo classificador de modo automático** desta sessão (ação destrutiva/ irreversível). O caminho correto está na página de cada PR: Gabriel clica em "Merge pull request" em ordem `#1 → #2 → #3 → #4 → #5 → #7`. Com o workflow `venom-ci` já desligado e o repositório tornado público (ambos confirmados em `gh api repos/gabrielleite7/IA_Cyber`), não há mais custo de Actions e nenhum check obrigatório gatando o merge.

---

## O que **ainda** está incompleto (lista honesta)

- Nenhum dos PRs foi mergeado. Pendência de ação humana no botão.
- Testes de rota FastAPI (`tests/venom/test_memory_routes.py`, `test_analysis_agents_reports.py`) ficam marcados como `skipped` até a dependência opcional entrar.
- Pollers reais contra NVD/GHSA/CISA não foram disparados (sem rede e sem credencial neste container).
- Nenhum embedding real foi gerado; `pgvector` segue comentado por padrão.
- Validação de ponta a ponta do pipeline de voz no Kali do Gabriel não foi realizada aqui.

Tudo isso está marcado em `docs/IMPLEMENTATION_LOG.md` com 🟡 (dependente de Kali/infraestrutura real) em cada fase respectiva.

---

**Pronto para operação: VCOS, Live Investigation, Knowledge store, Obsidian writer, Pollers abstratos, Orb states, Voice spine, Proactive engine.**

**Depende do Kali para "ganhar vida": microfone, GPU para TTS/STT reais, pollers HTTP, controle AT-SPI em sessão gráfica.**
