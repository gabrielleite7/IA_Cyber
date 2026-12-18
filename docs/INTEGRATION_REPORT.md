# VENOM — Integration round

Branch: `claude/venom-integrations`
Suite venom: **330 passed, 5 skipped** (+9 testes; os 2 skips novos são os FastAPI route tests, cobertos por `pytest.importorskip` — rodam automaticamente onde o pacote `fastapi` está instalado).

## O que foi fechado

Pendências dos PRs #11 (organic) e #12 (code) que não dependiam do Kali:

### 1. ModelRouter ↔ Planner.interpreter / ContentWriter
`src/ultron/venom/code/model_bridge.py`
- `build_model_interpreter(router)` — envia requisição JSON para `ModelRouter`, parseia a resposta em `PlanStep`s; **fallback silencioso** para `default_interpreter` quando o JSON vem malformado ou o provider falha.
- `build_content_writer(router)` — pede ao modelo o conteúdo do arquivo; strippa code-fences e devolve só o texto. Falha dura se o provider lança, para o engineer tratar.
- Preserva policy de fallback já existente no router (Ultra→Super).

### 2. code/terminal.py ↔ ExecutionBroker
`src/ultron/venom/code/terminal.py`
- `register_file_tools(registry, sandbox)` — 10 ferramentas de arquivos (read, write, edit, delete, list, search_files, search_content, create_directory, move, copy).
- `register_terminal_tools(registry, broker)` — 7 ferramentas que rodam **exclusivamente** via `kali.broker.ExecutionBroker`: `execute_command`, `execute_script`, `install_dependency` (whitelist de managers), `inspect_process`, `inspect_logs`, `start_development_server`, `stop_development_server`.
- Nada escapa do broker: risco, allowlist, audit log e timeout continuam valendo.

### 3. FastAPI `/venom/code/*` + WebSocket
`src/ultron/server/venom_code_routes.py`, registrado em `api_routes.include_all_routes`:
- `POST /venom/code/plan` — devolve o plano
- `POST /venom/code/run` — executa o `AutonomyLoop` com limites configuráveis
- `POST /venom/code/cancel` — cancela o loop em execução
- `GET /venom/code/events` — histórico de eventos
- `WS /venom/code/ws` — streaming do `EventBus` para a UI (thread-safe via `loop.call_soon_threadsafe`)
- Import e registro são `try/except`-protegidos para o servidor continuar bootando se algo faltar.

### 4. OrganicLoop ↔ Voice Spine
`src/ultron/venom/organic_voice.py`
- `OrganicVoiceBridge(speaker, policy)` com:
  - `quiet` mode
  - `max_per_tick` (top K por confiança)
  - `cooldown_s` por kind (evita repetir o mesmo tipo de proposal)
  - `max_length_chars` (frases curtas pra TTS)
- Templates por kind (`learn`, `recall`, `ask`, `act`) em pt-BR.
- `Speaker` é um Protocol: produção aponta pro `voice.TextToSpeech`, testes usam spy.

### 5. Migrations Supabase 0003–0005
- `0003_venom_identity.sql` — identity + traits + blocks + objectives + principles + history digest
- `0004_venom_experience.sql` — lessons (jsonb + GIN index) + experiences (raw audit)
- `0005_venom_temporal_graph.sql` — entities + facts bitemporais (valid_from/valid_until + recorded_at + provenance), indexes p/ 1-hop lookups

Nenhuma migração **aplicada remotamente** aqui: ficam disponíveis para o Gabriel rodar no projeto `venom-ai` (ref `puirseeelwcwvsttcbbe`).

## Testes

`tests/venom/test_integrations.py` — 9 testes + 2 route tests guarded por `importorskip("fastapi")`.

Cobertura:
- fallback silencioso do interpreter quando o modelo retorna JSON ruim
- parsing de um plano válido com `depends_on` resolvido por título
- content_writer removendo fences
- terminal: comando SENSITIVE exige `confirmed=True`; `install_dependency` rejeita manager não-whitelistado; file_tools funcionam end-to-end
- voice: `max_per_tick`, `quiet`, cooldown por kind
- `/venom/code/plan`, `/venom/code/run`, `/venom/code/events`, `/venom/code/cancel` (onde FastAPI disponível)

## Invariantes preservadas

- Zero API nova paga; Nemotron continua único provider
- Nenhum comando shell fora do `ExecutionBroker`
- `SandboxedFiles` segue bloqueando path traversal e protegendo `.env`/`.pem`
- `AutonomyLoop` segue com limites e cancel()
- Supersede nunca apaga: nos schemas Supabase `superseded_by` aponta pro novo id

## Pendente (Kali / UI, fora do sandbox)

- Aplicar migrations 0003–0005 no Supabase remoto (Gabriel executa)
- Backends reais de voz (Piper/Whisper) ligados ao `OrganicVoiceBridge.speaker`
- UI `apps/venom-desktop` consumindo `/venom/code/ws`
- Validação ao vivo no Kali
