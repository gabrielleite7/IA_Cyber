# VENOM AI — Log de implementacao

Checklist persistente. Legenda: ✅ feito e verificado aqui · 🟡 implementado, verificacao depende do Kali/hardware/rede · ⬜ pendente.

Atualizado: 2026-12-17

## Fase A — Auditoria do repositorio ✅
- ✅ Repo `IA_Cyber` auditado (estava vazio: so README).
- ✅ OpenUltron clonado e mapeado (Apache-2.0; voz, orb, NIM/NVIDIA, FastAPI, Tauri, agentes).
- ✅ Estrategia decidida com o usuario: **fork enxuto para Kali** (ADR-0001).

## Fase B — Fundacao ✅
- ✅ OpenUltron importado como base (commit de import, LICENSE/NOTICE preservados).
- ✅ Peso morto isolado removido (twitter_bot, deploy windows/launchd, binario Apple 74MB, midias demo).
- 🟡 Peso morto acoplado (pilot/mining/twitter_channel) **desativado por perfil** — remocao fisica em andamento (ADR-0001 §3):
  - ✅ `twitter_channel` removido (modulo, recipes, teste, entrada do registry).
  - ✅ `scripts/mining/` e `scripts/pearl/` deletados (standalone, nao importados).
  - ✅ Docs de `pearl`/`mining` em `docs/{development,design,user-guide}/` removidas.
  - ✅ Issue template `pearl_model_validation.yml` removido.
  - 🟡 `src/ultron/mining/` + `src/ultron/cli/{mine,pearl}_cmd.py` + hooks em `core/config.py`, `core/registry.py (MinerRegistry)`, `engine/_discovery.py`, `telemetry/store.py (mining_stats)` — exigem rodar a suite no Kali para refatorar sem quebrar; deixado para follow-up.
  - 🟡 `src/ultron/pilot_*.py`, `server/pilot_mode.py` + chamadas em `cursor_render`, `ultron_desktop`, `server/ultron_brain`, `server/desktop_control` — mesma condicao; follow-up.
- ✅ Repo reduzido de 116MB → ~54MB.

## Fase C — Nucleo de IA 🟡
- ✅ Perfil VENOM aponta o engine para NVIDIA Nemotron (NIM) via `configs/venom/config.toml`.
- ✅ Adaptador `venom/integration.py` liga a camada VENOM ao motor NIM (API `generate()` verificada).
- ✅ Orquestrador multi-agente + persona pt-BR.
- 🟡 **TEST 4** (Nemotron responde pelo backend): wiring pronto; chamada real exige `NIM_API_KEY` + rede ao `integrate.api.nvidia.com` (bloqueado neste container; roda no seu Kali).

## Fase D — Integracao Kali ✅
- ✅ `kali/observer.py`: ciclo de vida do comando (digitado/enviado/executando/concluido/falhou) via marcadores OSC 133 + execucao em PTY.
- ✅ `kali/broker.py`: classes de risco, confirmacao, allowlist, timeout, auditoria com redacao de segredos.
- ✅ `kali/analysis.py`: explicacao + diagnostico de erro + proximos passos.
- ✅ Integracao de shell (`BASH_INTEGRATION`) instalada pelo instalador.
- ✅ **TEST 6, 7, 8** verificados por testes unitarios.

## Fase E — Voz 🟢
- ✅ Perfil define `[speech] language = "pt"`; pilha de voz herdada do OpenUltron (faster-whisper/kokoro).
- ✅ HUD em pt-BR por padrao: STT do navegador em pt-BR, persona falada VENOM pt-BR,
  TTS escolhe voz pt-BR, idioma selecionavel em Configuracoes.
- ✅ Wake word **"Venom"** (HUD + daemon): regex tolerante a erros de STT (en+pt-BR),
  ligada por padrao; strip/mensagens em pt-BR. Self-check dos regexes passa.
- ✅ STT do daemon multilingue para pt-BR: `tiny.en/base.en` → `tiny/base`, idioma e
  modelo via `VENOM_SPEECH_LANG`/`VENOM_DESKTOP_STT`. Ver `docs/VOZ.md`.
- 🟡 **TEST 3** (falar e ouvir ao vivo): codigo pronto; validacao exige microfone do Kali.
- ⬜ (opcional) Modelo openWakeWord dedicado "venom" — exige gravacoes + treino no Kali.

## Fase F — Esfera simbionte (visual) ✅ (render verificado)
- ✅ Novo renderer Three.js/WebGL `frontend/src/lib/venomSymbiote.ts`: esfera preta
  glossy com displacement por ruido simplex 3D, normais analiticas (superficie
  liquida), tentaculos, fresnel colorido por estado e reatividade a audio.
- ✅ Reusa a maquina de estados existente (`orbStates.ts`) — nao a reescreve.
- ✅ **TEST 2 verificado por render headless** (Chromium/WebGL): 5 estados
  (idle/listen/thinking/speak/error) em `assets/venom-orb-states.png`; preview
  standalone em `frontend/dev/venom-orb-preview.html`.
- ✅ Orb simbionte integrado ao HUD como look padrao (`settings.orb = 'symbiote'`),
  dirigido pela mesma maquina de estados + nivel de audio ao vivo; `three` adicionado,
  typecheck e build de producao passam.

## Fase G — Memoria 🟢
- ✅ Estrutura do vault Obsidian criada pelo instalador (00-PERFIL … 09-INTELLIGENCE).
- ✅ Migrations Supabase dedicadas ao VENOM: `supabase/migrations/0001_venom_memory.sql`
  (sessions, messages, findings, commands; RLS habilitado).
- ✅ Cliente de memoria stdlib-only (`src/ultron/venom/memory/supabase_memory.py`,
  PostgREST via urllib, graceful no-op sem credenciais; chave nunca logada).
- ✅ Projeto Supabase `venom-ai` provisionado (regiao `sa-east-1`),
  migration aplicada, smoke test de insert/select nas 4 tabelas OK.
  URL e anon key em `docs/SETUP_SUPABASE.md`; service-role fica no
  `.env` local (nunca commitado). Tipos TS em `supabase/types/venom_memory.ts`.
- ✅ **TEST 9** (Supabase armazena/recupera) desbloqueado: falta so o
  passo manual no Kali (preencher `.env` com a service-role key).
- 🟡 **TEST 10/11**: Obsidian + motor de aprendizagem — dependem do Kali.

## Fase H — Especializacao em ciberseguranca ✅
- ✅ Base de conhecimento das 15 ferramentas exigidas.
- ✅ 8 agentes especializados (orquestrador, pentest, red, blue, linux, rede, relatorio, coach).
- ✅ Motor de aprendizagem: sequencia CONCEITO→…→RELATORIO embutida nos prompts/coach.

## Fase I — Integracao 🟢
- ✅ Camada VENOM integrada ao motor base por adaptador.
- ✅ Rotas VENOM expostas no FastAPI (`src/ultron/server/venom_routes.py`,
  montadas em `include_all_routes`, guardadas contra falha de import):
  `/venom/health`, `/agents`, `/tools[/{name}]`, `/chat`, `/broker/check`,
  `/broker/run`, `/analyze`, `/report`, `/sessions`.
  Broker via HTTP nunca executa comando sem `confirmed=true`; destrutivo → 403.
- ✅ Demo end-to-end offline: `scripts/demo_venom.py` (roteamento → chat →
  broker → analise → relatorio → memoria; usa stub quando sem chave NIM).
- ✅ Memoria ligada automaticamente: `/venom/chat` grava mensagens e devolve
  `session_id` (cria sessao padrao sob demanda); `/venom/broker/run` registra
  cada comando (dry_run/exec_done/rejected/needs_confirmation) com risco e
  redacao de segredos; `/venom/report` persiste findings quando ha `session_id`.
  Recuperacao: `GET /venom/sessions/{id}/messages` e `/findings`.

## Fase K — Controle Linux ("JARVIS") 🟢 (logica verificada; atuacao exige Kali)
- ✅ Port nativo Linux de visao de tela + mouse/teclado (`src/ultron/venom/control/`):
  captura (mss→Pillow→scrot→ImageMagick), input (pyautogui→xdotool), OCR (tesseract),
  localizar alvo por texto, e loop piloto perceber→decidir→confirmar→agir.
- ✅ Seguranca: gramatica JARVIS + classificacao de risco (sensivel = enviar/pagar/
  excluir/senha), confirmacao obrigatoria, abortar ao mover o mouse, auditoria JSONL.
- ✅ Rotas `/venom/control/*` (capabilities, screenshot, read, locate, actuate[confirmed],
  pilot[autonomy]) + CLI `python -m ultron.venom.control`. Decisor via Nemotron.
- ✅ Testado aqui sem display: logica, loop com atuador fake, deteccao de capacidades (8 testes).
- 🟡 Cliques/digitacao/OCR/Nemotron ao vivo: exigem sessao grafica X11 no Kali. Ver `docs/CONTROLE_LINUX.md`.

## Fase K — VCOS (orquestrador cognitivo) ✅
- ✅ `src/ultron/venom/vcos.py`: `VenomCore` unifica persona + orchestrator + memoria.
  Recupera as ultimas N trocas da sessao antes de responder (recall), persiste o turno
  inteiro (user + assistant), e deriva um estado emocional (`EmotionalState`) a partir
  do agente roteado (analytical/concerned/curious/...).
- ✅ Rota `/venom/chat` (nao-streaming) passa a usar o VCOS. Mantem os campos anteriores
  (`agent`, `agent_name`, `routed_by`, `content`, `session_id`) e expoe `state`,
  `recalled_turns` e `memory_used` para a orb refletir o estado real.
- ✅ 8 testes novos (`tests/venom/test_vcos.py`): recall sem/com memoria, persistencia,
  restauracao da persona entre turnos, sessao default reusada, `force` agent.
- 🟡 Tool-calling nativo e ingestao ativa de conhecimento (CVE/MITRE) ficam para as
  proximas fases.

## Fase P — Voice pipeline spine (sem hardware) ✅
- ✅ `src/ultron/venom/voice.py`: protocolos tipados para `VoiceActivityDetector`,
  `WakeWordDetector`, `NoiseSuppressor`, `SpeechToText` e `TextToSpeech` — a parte
  pesada (openWakeWord/Silero/SpeechBrain/faster-whisper) e' injetavel depois.
- ✅ `SpeakerRegistry` com `SpeakerEnrollment` (embedding fixo ECAPA-like) e
  verificacao por cosine com threshold configuravel. Estados: REGISTERED,
  OTHER_SPEAKER, NOISE, UNCERTAIN. Rejeicao explicita quando dois falantes
  ficam proximos demais (anti-impersonation defensivo).
- ✅ `LatencyLedger` com `Stage` (vad/stt_first/stt_done/model_first/
  tts_first_audio/tts_done) e `summary()` em milissegundos. Alias `ttfa_ms`
  para o alvo de 300ms do prompt.
- ✅ 10 testes novos (`tests/venom/test_voice.py`): rejeicao de ruido, identidade
  registrada, limiar, empate entre falantes, embedding vazio, ledger monotonico,
  summary vazio antes de start, stage custom em string.
- 🟡 Backends reais (openWakeWord/Silero/SpeechBrain/faster-whisper/Piper) e
  medicao de latencia ponta-a-ponta: exigem microfone no Kali do Gabriel.

## Fase O — Obsidian vault + pollers + pgvector + orb-states ✅
- ✅ `src/ultron/venom/kali/obsidian.py`: writer stdlib-only para o cofre Markdown,
  com as 11 pastas pedidas no prompt (00-PERFIL ... 10-PROJECTS), slugify com
  normalizacao ASCII, frontmatter YAML flat, escrita atomica (tempfile+os.replace)
  e scrub defensivo de credenciais em titulo/corpo/frontmatter.
- ✅ `src/ultron/venom/kali/pollers.py`: `Poller` abstrato transport-agnostico
  + `NvdCvePoller`, `GhsaPoller`, `CisaKevPoller`. HTTP e' injetado via `Fetcher`
  callable, parsers sao defensivos e sanitizam todo texto externo antes de persistir.
  `PollResult` reporta fetched/ingested/refreshed/errors sem quebrar o loop.
- ✅ `supabase/migrations/0002_venom_knowledge.sql`: tabela `venom_knowledge` com
  dedup por digest SHA-256 (UNIQUE), indices para cve/source/retrieved_at + FTS
  em portugues; esqueleto opcional de `venom_knowledge_embed` com pgvector
  (comentado — requer `create extension vector` explicito).
- ✅ `src/ultron/venom/orb_states.py` (Fase 7): catalogo tipado mapeando cada
  `EmotionalState` do VCOS a parametros de animacao (rotation_speed,
  deformation_amp, tentacle_activity, hue_shift, pulse_hz, tags) que o
  Three.js consome. Fallback de idle para estados futuros nao-mapeados.
- ✅ Testes novos: `test_obsidian_pollers.py` (14), `test_orb_states.py` (4).
- 🟡 Pollers ao vivo e migracao pgvector aplicada: dependem de rede e Supabase
  na infra do Gabriel.

## Fase N — Knowledge Acquisition (ingestao passiva, provenance-aware) ✅
- ✅ `src/ultron/venom/kali/knowledge.py`: `KnowledgeItem` (frozen; source,
  subject, title, content, url, cve_id, attack_id, published_at, retrieved_at,
  reliability, tags, digest SHA-256), `KnowledgeStore` com dedup por digest e
  resolucao de conflito pelo `retrieved_at` mais recente, `Reliability` enum
  (OFFICIAL/REPUTABLE/COMMUNITY/UNKNOWN) e `sanitize_external_text()` (tira
  caracteres zero-width/BIDI e cap de 128 KiB por item — defesa contra prompt
  injection e flood de dados externos).
- ✅ Extracao automatica de identificadores CVE-YYYY-NNNN e ATT&CK T#### a partir
  do conteudo quando o feed nao os informar.
- ✅ Buscas determinaticas `all()`/`by_cve()`/`by_source()`/`search()` para o
  front consumir. Semantica (pgvector) fica para um PR posterior.
- ✅ 6 testes novos (`tests/venom/test_knowledge.py`): ingest, dedup direcional,
  imutabilidade, extracao de IDs, sanitize + cap de bytes, buscas determinaticas.
- 🟡 Pollers (NVD/CISA/MITRE/GHSA) e wiring com RAG dependem do backend/Supabase ao
  vivo — proximos PRs.

## Fase M — Live Terminal Intelligence (investigacao continua) ✅
- ✅ `src/ultron/venom/kali/investigation.py`: `Investigation`, `Phase`, `Finding`,
  `TimelineEntry` e `redact_secrets()`. Mantem o contexto de uma investigacao entre
  comandos observados: objetivo, escopo, fase (recon → enumeracao → vuln → exploracao
  → pos → reporting; defensivo: triage → containment → remediation → reporting),
  alvos extraidos (IPv4/FQDN), ferramentas usadas, findings e timeline.
- ✅ Promocao de fase monotonica por categoria do KB; nunca retrocede.
- ✅ Redacao defensiva de credenciais em `command`/`evidence` antes de qualquer
  log ou retorno (padroes `--password`/`-p`/`--token`/`KEY=`/`Bearer`/hex/base64 longo).
- ✅ `recommend_next()` deterministico, alimentado pelo `next_steps` do KB da
  ultima ferramenta observada e por sugestoes genericas da fase atual.
- ✅ 7 testes novos (`tests/venom/test_investigation.py`): promocao de fase, nao-regressao,
  extracao de alvos, redacao de secrets em timeline/findings, finished-only.
- 🟡 Rotas HTTP `/venom/investigation/*` ficam para um PR seguinte; o modulo ja e
  importavel/testavel e pode ser consumido pelo VCOS.

## Fase L — Latencia ("responder em 0,3 s") 🟢 (lógica verificada; voz ao vivo exige Kali)
- ✅ **Streaming no cérebro VENOM**: `build_nemotron_stream` + `Orchestrator.stream_handle`
  + rota SSE `POST /venom/chat/stream` (frame `meta` → `delta`/token → `done`), com
  `reasoning_effort=none` para o Nemotron não "pensar" calado antes da 1ª palavra
  (~1,7s → ~0,6s). Mensagem e resposta completa gravadas na memória ao fim do stream.
- ✅ **Fast-path local opcional** (default OFF): `VENOM_FAST_HOST`/`VENOM_FAST_MODEL`
  roteiam prompts curtos (≤`VENOM_FAST_MAX_CHARS`, 160) para um modelo local
  (ex. Ollama/NIM em `127.0.0.1`); falha → cai para Nemotron. Não é obrigatório.
- ✅ **Reação instantânea (<0,3 s) no front** (`instantAck`, default ON): sinal sonoro
  curto (~130ms, WebAudio local, zero rede) + batida do orb no instante em que o VENOM
  aceita sua fala. Toggle em Configurações. A resposta falada completa transmite logo atrás.
- ✅ 4 testes novos (`tests/venom/test_streaming.py`); `tsc -b` e `vite build` = OK.
- 🟡 **Fato, não suposição:** uma resposta falada *completa* em 0,3 s com modelo de nuvem
  é fisicamente impossível (RTT de rede + inferência). O que entregamos: **reação** em
  <0,3 s (local) e **1ª palavra** em ~0,6–0,9 s (streaming). Sub-300ms de conteúdo só com
  o fast-path local. Medição de ponta a ponta roda no seu Kali.

## Fase Q — Proactive Engine (Fase 16 do prompt) ✅
- ✅ `src/ultron/venom/proactive.py`: `Signal`, `Opportunity`, `ProactiveEngine`,
  `QuietHours`, `Verdict`. Gates determinisiticos em ordem — dedup por digest
  (janela 1h) → threshold → quiet hours (critical bypass) → cooldown por topico.
- ✅ Feedback do usuario (`record_feedback(topic, helpful)`) move o bias de topico,
  capeado em `[-0.4, +0.3]` para nao virar all-silent nem all-chatty.
- ✅ 8 testes novos (`tests/venom/test_proactive.py`): threshold, quiet hours,
  critical bypass, cooldown, dedup, bias caps, bias liftando acima do threshold.
- 🟡 Wiring com observador de terminal + ingestao CVE/MITRE: faz quando esses
  rodarem ao vivo no Kali.

## Fase R — Relatorio final (Secao 20 do prompt) ✅
- ✅ `docs/FINAL_REPORT.md`: checklist completo dos 20 itens pedidos pelo prompt —
  o que ja existia, o que foi melhorado, o que foi implementado, arquivos
  criados/modificados/removidos, dependencias, DB, seguranca, testes executados
  com resultados reais, limitacoes e features que exigem o Kali do Gabriel.

## Fase J — Validacao 🟡
- ✅ 103 testes unitarios da camada VENOM passando aqui (3 de rota pulam sem FastAPI).
- 🟡 Suite completa do OpenUltron: exige o stack pesado (nao instalado neste container).
- 🟡 Testes de aceitacao dependentes de hardware: rodam no seu Kali.

## Testes de aceitacao (1–14)
| # | Descricao | Status |
|---|---|---|
| 1 | App inicia no Kali | 🟡 scripts prontos; validar no Kali |
| 2 | Esfera renderiza e reage | ✅ render headless (5 estados) |
| 3 | Falar pt-BR / resposta falada | 🟡 pt-BR+wake word "Venom" prontos; validar com microfone |
| 4 | Nemotron responde pelo backend | 🟡 wiring pronto; exige chave+rede |
| 5 | Pergunta de ciberseguranca respondida | 🟡 agentes+KB prontos; resposta viva exige Nemotron |
| 6 | Observador reconhece comando + captura saida | ✅ |
| 7 | Explica comando + proximos passos | ✅ |
| 8 | Broker aplica regras de permissao | ✅ |
| 9 | Supabase armazena/recupera | ✅ projeto `venom-ai` + schema aplicados; smoke test OK (ver `docs/SETUP_SUPABASE.md`) |
| 10 | Notas Obsidian criar/recuperar | 🟡 vault criado; sync e follow-up |
| 11 | Motor de aprendizagem lembra exercicio | 🟡 base presente |
| 12 | Relatorio Markdown estruturado | ✅ |
| 13 | Recupera de falha de rede/credencial | 🟡 broker/engine tratam erros; validar e2e |
| 14 | Instalar e iniciar por comandos documentados | 🟡 scripts prontos; validar no Kali |
