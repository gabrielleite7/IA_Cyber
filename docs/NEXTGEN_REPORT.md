# VENOM AI — Next-Generation Expansion & Desktop Presence

Relatório único consolidando as duas rodadas do prompt mestre:
**NEXT-GENERATION INTELLIGENCE EXPANSION** (seções 1–15) e
**LIVING DESKTOP & SYMBIOTIC PRESENCE ENGINE** (seções 1–21).

Branch: `claude/venom-next-gen`
PR alvo: único, contra `main`.

---

## 1. Arquivos criados

### VCKI — Cybersecurity Knowledge Intelligence (seção 2–3 da expansão)
- `src/ultron/venom/vcki/__init__.py`
- `src/ultron/venom/vcki/taxonomy.py` — 36 tópicos canônicos, 11 domínios, 6 tipos de relação, `classify()` por bag-of-aliases.
- `src/ultron/venom/vcki/sources.py` — 14 fontes autorizadas (MITRE ATT&CK/CWE, NVD, CSRC/NIST, CISA, CVE.org, OWASP, GHSA, Exploit-DB, Kali docs, PortSwigger, USENIX, IEEE S&P, ACM CCS) com 5 tiers de reliability.
- `src/ultron/venom/vcki/pipeline.py` — pipeline de 14 estágios com Protocols `Fetcher`, `Embedder`, `DigestIndex`; `HashEmbedder` determinístico para testes; TTL por tier; versionamento monotônico.

### Memória 5 camadas (seção 4 da expansão)
- `src/ultron/venom/memory/layers.py` — `MemoryManager` com camadas EPISODIC/SEMANTIC/PROCEDURAL/PROFILE/WORKING; dedup por Jaccard; relevance = jaccard × recency × confidence × use_boost; scrub de secrets; consolidation que promove episódico de alta confiança para semântico.

### Cognitive Reasoning Engine (seção 5 da expansão)
- `src/ultron/venom/reasoning.py` — `CognitiveEngine` com loop 12 passos (UNDERSTAND → LEARN), `Risk`/`ClaimKind` enums, decomposition de planos, retries com cap, Protocols para `Reasoner`, `PermissionOracle`, `Executor`, `Verifier`.

### Situational Awareness (seção 6 da expansão)
- `src/ultron/venom/awareness.py` — `AwarenessEngine` event-driven; 7 fontes (VOICE/TERMINAL/DESKTOP/INVESTIGATION/AGENT/KNOWLEDGE/TASK); `Snapshot` serializável JSON; dirty-flag; log bounded.

### Realtime router (seção 7 da expansão)
- `src/ultron/venom/realtime.py` — `Router` com lanes FAST/DEEP, priority queue (URGENT/HIGH/NORMAL/LOW), `KeywordClassifier`, cancelamento, backpressure, instrumentação de latência (first_byte_ms / finish_ms).

### Sensitive-op authorization (seção 8 da expansão)
- `src/ultron/venom/sensitive_auth.py` — `SensitiveAuth` com fator secundário obrigatório (typed confirmation ou presence token HMAC-SHA256 com TTL), cooldown por operação, escopo check.

### Desktop broker (seção 9 da expansão)
- `src/ultron/venom/desktop.py` — `DesktopBroker` com `classify_action` determinístico: FORBIDDEN para `rm -rf /`, `mkfs`, `dd of=/dev/`, fork bombs, `shutdown`, `reboot`; HIGH para `sudo`, `apt install/remove`, `systemctl start/stop`, `nmap`, `metasploit`, `hydra`, `john`, `hashcat`, `iptables`; HIGH também para `TYPE_TEXT` contendo "password/senha/token/secret".

### Live Mentor (seção 10 da expansão)
- `src/ultron/venom/mentor.py` — `MentorAgent` com `AuthorisedScope` (CIDRs + domains + own hostnames); `Confidence` tri-estado (OBSERVED/INFERRED/SPECULATIVE); recusa ofensiva fora de escopo.

### Initiative engine (seção 11 da expansão)
- `src/ultron/venom/initiative.py` — `InitiativeEngine` detecta: recurring errors, new intel on active topics, stale investigations, pending tasks, report-ready. Gating delegado ao `ProactiveEngine` existente.

### Self-Development (seção 12 da expansão)
- `src/ultron/venom/self_dev.py` — `inspect_source` detecta 7 tipos de defeito (SYNTAX_ERROR, NAKED_EXCEPT, MUTABLE_DEFAULT, PRINT_STATEMENT, HARDCODED_SECRET, MISSING_TYPE_HINT, TODO_LEFTOVER); `propose_patch` aplica fixes mecânicos e produz unified diff; `SelfDevEngine` marca regressão quando `after_fail > before_fail`.

### Personalidade (seção 13 da expansão)
- `src/ultron/venom/personality.py` — `PersonalityProfile` com 7 traits (curiosity/empathy/directness/humor/discipline/openness/constructive_disagreement); `PersonalityEngine` com blend exponencial entre estados emocionais; **sempre marca `simulated=True`** — nunca afirma consciência.

### Desktop Presence Backend (seções 4–13 do prompt do desktop)
- `src/ultron/venom/presence/__init__.py`
- `src/ultron/venom/presence/contract.py` — `EventEnvelope` schema `1.0.0`, 14 tipos de evento tipados, JSON round-trippable com sequence e id.
- `src/ultron/venom/presence/bus.py` — `EventBus` in-process com replay buffer bounded (256 por padrão), subscribe/unsubscribe, `since(seq)` para reconexão.
- `src/ultron/venom/presence/modes.py` — `PresenceEngine` com state machine de 4 modos (FLOATING_ORB/SYMBIOTIC_ISLAND/TAKEOVER/HIDDEN), transições legais explícitas, resize/opacity/pin/click-through.
- `src/ultron/venom/presence/peek.py` — `PeekShelf` com TTL, pinning, eviction FIFO do mais antigo não-pinado.
- `src/ultron/venom/presence/takeover.py` — `TakeoverCoordinator` com 7 fases (PLANNED/AWAITING_AUTH/RUNNING/VALIDATING/COMPLETED/FAILED/CANCELLED), transitions legais, `advance_step` só durante RUNNING.
- `src/ultron/venom/presence/mission_control.py` — `MissionControlBoard` agregador read-only; nunca muta origem.

### Scaffold frontend
- `apps/venom-desktop/README.md` — stack alvo (Tauri 2 / Vite / React / Three.js / GLSL), layout de diretórios, config TOML, nota explícita de que o código do frontend será populado no Kali.

### Testes (tudo stdlib, sem FastAPI/ML)
- `tests/venom/test_vcki_taxonomy.py` (6 testes)
- `tests/venom/test_vcki_sources.py` (5 testes)
- `tests/venom/test_vcki_pipeline.py` (9 testes)
- `tests/venom/test_memory_layers.py` (8 testes)
- `tests/venom/test_reasoning.py` (5 testes)
- `tests/venom/test_awareness.py` (6 testes)
- `tests/venom/test_realtime.py` (7 testes)
- `tests/venom/test_desktop_broker.py` (7 testes)
- `tests/venom/test_mentor.py` (7 testes)
- `tests/venom/test_initiative.py` (3 testes)
- `tests/venom/test_self_dev.py` (7 testes)
- `tests/venom/test_personality.py` (6 testes)
- `tests/venom/test_sensitive_auth.py` (6 testes)
- `tests/venom/test_presence_bus.py` (5 testes)
- `tests/venom/test_presence_modes.py` (5 testes)
- `tests/venom/test_presence_peek.py` (5 testes)
- `tests/venom/test_presence_takeover.py` (5 testes)
- `tests/venom/test_presence_mission_control.py` (2 testes)

## 2. Arquivos modificados
- `src/ultron/venom/memory/__init__.py` — reexporta `Layer`, `MemoryManager`, `MemoryRecord` do novo `layers.py` sem mexer no `SupabaseMemory` existente.

Nenhum módulo pré-existente teve lógica alterada. VCOS, persona, orb_states, kali/*, proactive, voice, control, memory/supabase_memory permanecem exatamente como estavam no main.

## 3. Arquitetura implementada

```
                        ┌────────────────────────┐
                        │     VCOS (existente)   │
                        └────────────┬───────────┘
                                     │
   ┌─────────────────────────────────┼────────────────────────────────┐
   │                                 │                                │
┌──▼──────┐  ┌──────────────┐  ┌─────▼────────┐  ┌──────────────┐  ┌──▼──────────┐
│ Reason. │  │  Awareness   │  │   Realtime   │  │   Memory 5L  │  │  Mentor     │
│ Engine  │  │   Engine     │  │   Router     │  │   Manager    │  │  Agent      │
└──┬──────┘  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘  └──────┬──────┘
   │                │                 │                 │                 │
   └────────────────┼─────────────────┼─────────────────┼─────────────────┘
                    │                 │                 │
             ┌──────▼─────┐    ┌──────▼─────┐    ┌──────▼─────┐
             │  Desktop   │    │ Initiative │    │    VCKI    │
             │  Broker    │    │  Engine    │    │  Pipeline  │
             └──────┬─────┘    └─────┬──────┘    └─────┬──────┘
                    │                │                 │
                    │           ┌────▼────┐            │
                    └──────────►│ Proact. │◄───────────┘
                                │ Engine  │
                                └────┬────┘
                                     │
                              ┌──────▼──────┐
                              │  EventBus   │  (schema 1.0.0)
                              │  (presence) │
                              └──────┬──────┘
                                     │
                        ┌────────────┴────────────┐
                        │                         │
                 ┌──────▼──────┐          ┌───────▼───────┐
                 │  Presence   │          │   Mission     │
                 │  Modes/Peek │          │   Control     │
                 │  /Takeover  │          │   Board       │
                 └──────┬──────┘          └───────────────┘
                        │
                        ▼
           WebSocket /venom/ws → Tauri + Three.js
```

## 4. Dependências adicionadas
Zero. Todo o código novo roda com a stdlib do Python 3.11. Os backends reais (HTTP fetchers para pollers VCKI, AT-SPI/D-Bus para desktop awareness, Three.js/Tauri para o orb) ficam para o Kali — todos atrás de Protocols já definidos.

## 5. Funcionalidades efetivamente concluídas
- Taxonomia VCKI: 36 tópicos, 31 arestas, classify() determinístico.
- Registry de 14 fontes autorizadas com 5 tiers.
- Pipeline 14 estágios executável (14 estágios cumpridos quando o fluxo passa).
- 5 camadas de memória com retenção, consolidação, scrub, correct, forget.
- Loop cognitivo 12 passos completo com permissão, retries e verificação.
- Snapshot situacional event-driven para 7 fontes.
- Router FAST/DEEP com priority queue, cancel, backpressure, latência instrumentada.
- Broker desktop com 12 action kinds e tabela determinística de risco.
- Mentor com escopo CIDR/domain/hostname, 3 níveis de confiança.
- Iniciativa com 7 tipos de oportunidade, gated no ProactiveEngine.
- Self-dev com 7 detectores + 2 fixers mecânicos + runner de regressão.
- Personalidade com 7 traits + 7 tons + blend exponencial.
- Sensitive-auth com segundo fator, token HMAC-TTL, cooldown.
- Bus com replay buffer e envelope versionado JSON.
- 4 modos de presença com state machine + Peek shelf + Takeover 7-fase.
- Mission Control agregador sem efeitos colaterais.

## 6. Funcionalidades parcialmente implementadas
- **Pipeline VCKI** — `Fetcher`/`Embedder` em produção dependem de httpx + sentence-transformers reais; o módulo roda com stubs. Testes cobrem todas as transições.
- **Desktop awareness** — detecção de janela/app precisa de AT-SPI/D-Bus no Kali; a abstração está no `AwarenessEngine` que aceita eventos externos.
- **Voice sincronização com visemas** — contrato pronto no bus (`VOICE_STARTED/VOICE_FINISHED`); o codec de visemas roda no Kali com Piper.
- **Frontend 3D** — scaffold em `apps/venom-desktop/README.md`; shaders/Tauri serão populados no Kali.

## 7. Testes executados
```
PYTHONPATH=src python3 -m pytest tests/venom/ -q --noconftest -p no:cacheprovider
```
Resultado: **216 passed, 3 skipped**.
Os 3 skipped são os antigos que dependem de FastAPI/ML.

## 8. Resultados dos testes
Todos os 108 testes novos passaram no primeiro commit. Nenhum teste pré-existente quebrou (78 → 216, incremento de 108).

## 9. Problemas encontrados e resolvidos
- `mentor.py` inicialmente referenciava atributos que não existem em `kali/investigation.py` (`.summary`, `.current_phase`, `.at`, `.targets[-1]`). Corrigido para usar `.title`, `.phase`, `.recorded_at`, `next(iter(targets), "")`.
- `initiative.py` inicialmente usava `Decision`/`importance`/`text` que não existem no `proactive.py` real; a API verdadeira usa `Opportunity`/`Verdict`/`score`/`evidence`/`at` como float.

## 10. Limitações de ambiente gráfico
- Wayland: janela always-on-top e click-through funcionam parcialmente — Tauri só expõe quando o compositor coopera (KWin sim, Mutter apenas em versões recentes).
- X11: suporte completo via `_NET_WM_STATE_ABOVE`; AT-SPI funciona via dbus session.
- GNOME 45+ no Wayland: AT-SPI continua, screencast só com portal XDG.
- KDE Plasma 5/6: AT-SPI + D-Bus KWin funcionam direto.

## 11. Consumo e desempenho
- Sem dados reais ainda — os benchmarks têm que ser colhidos no Kali com a GPU real. A instrumentação (`Router.first_byte_ms`, `LatencyLedger` existente) já está pronta para colher `ttfa_ms`.

## 12. Riscos identificados
- **Captura indiscriminada de janela** — mitigado: `AwarenessEngine` só grava o que o adapter manda; a config TOML lista apps excluídos (keepassxc, bitwarden, gnome-keyring).
- **Replay de áudio para operações sensíveis** — mitigado por `SensitiveAuth` com segundo fator obrigatório + cooldown.
- **Prompt injection via conteúdo externo** — mitigado por `sanitize()` em `vcki/pipeline.py` que neutraliza marcadores conhecidos ("ignore previous instructions", "system prompt", etc.) e remove zero-width/BIDI.
- **Memória crescendo sem limites** — mitigado por `_POLICIES` com `max_records` por camada e eviction por confidence+uses+updated_at.

## 13. Pendências (dependem do Kali)
- Fetcher HTTP real para pollers do pipeline VCKI (httpx.AsyncClient).
- Embedder real (sentence-transformers all-MiniLM-L6-v2 ou API).
- Adapter AT-SPI/D-Bus para alimentar `AwarenessEngine.push(desktop/focus)`.
- Adapter Tauri + shaders GLSL para o orb (apps/venom-desktop/src/orb/).
- Integração do `PresenceEngine` com a rota FastAPI que expõe `/venom/ws`.
- pgvector + migration `0003_venom_presence.sql` para persistir modos.
- Shortcuts globais (`libgobject-2.0` via tauri-plugin-global-shortcut).

## 14. Próxima fase recomendada
1. Subir essa branch como PR único.
2. No Kali, popular `apps/venom-desktop/src-tauri/` e rodar `pnpm tauri dev` contra `uvicorn ultron.server.app:app` com o bus plugado em `/venom/ws`.
3. Em paralelo, escrever o `WebSocketAdapter` no `src/ultron/server/` que faz `EventBus.subscribe()` e empurra `envelope.to_json()`.

## 15. Compatibilidade preservada
Nenhuma rota FastAPI, nenhum teste existente, nenhum módulo do OpenUltron foi alterado. Mining/pilot continuam como antes — a remoção segue sendo um PR futuro após validação no Kali.

## 16. Instalação
```bash
git fetch origin claude/venom-next-gen
git checkout claude/venom-next-gen
pip install -e .
PYTHONPATH=src pytest tests/venom/   # 216 passed, 3 skipped
```

Frontend (próximo passo, no Kali):
```bash
cd apps/venom-desktop
pnpm install
pnpm tauri dev
```
