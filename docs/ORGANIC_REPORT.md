# VENOM AI — Organic Intelligence & Autonomous Evolution Engine

Branch: `claude/venom-organic`
Suite: **301 passed, 3 skipped** (stdlib pytest, `PYTHONPATH=src`).

This round folds together two prompts:

1. **Open-Source Intelligence & Organic Autonomy Expansion** — pattern
   transplant from Letta, Mem0, Graphiti and DSPy, implemented as
   stdlib modules so zero new paid APIs are added.
2. **Organic Intelligence & Autonomous Evolution Engine** — context
   awareness with confidence tagging, skill evolution, self-healing,
   digital twin, personal learning, and a unified organic loop.

All new modules are deterministic, serialisable, and side-effect-free;
no execution happens here — enactment stays behind the existing
Permission Broker (`venom.control`). NVIDIA Nemotron remains the sole
LLM provider.

## New modules

| Module | Pattern | What it does |
| --- | --- | --- |
| `venom.identity` | Letta agent-state | Persistent identity, 8 traits, editable memory blocks, principles, objectives, interaction digest. |
| `venom.experience` | Mem0 lessons | Lessons only emitted on evidence floor + non-trivial strategy; recall by context similarity; supersede, never delete. |
| `venom.curiosity` | — | Gap detection + deterministic gating (threshold → quiet → cooldown → budget → dedupe); bounded explorations. |
| `venom.temporal_graph` | Graphiti | Bitemporal knowledge graph: valid-time + transaction-time, auto-supersedes, 1–N-hop neighbours, provenance per fact. |
| `venom.prompt_opt` | DSPy | `Signature`/`Demo`/`PromptProgram`/`Optimizer` — grid-search over instructions × demos × temperature × max_tokens, deterministic (seeded). |
| `venom.missions` | — | Mission lifecycle (planned → scheduled → running → paused → terminal) on top of the existing `CognitiveOrchestrator`. |
| `venom.skills` | — | Versioned skills with sandbox → approval → publish; destructive skills require explicit approver. |
| `venom.healing` | — | Circuit breaker (closed/open/half-open), exponential backoff, recovery policies, incident log. |
| `venom.digital_twin` | — | Blast-radius analysis for proposed changes; graded risk; rollback plans; approvals list. |
| `venom.learning` | — | Evidence-based competence map, adaptive mentor with stretch-level exercise selection and tone per level. |
| `venom.context_awareness` | — | Confidence-tagged facts (OBSERVED_FACT > MEMORY > INFERENCE > HYPOTHESIS), per-app slices, promote on confirmation. |
| `venom.organic` | — | Unifies awareness + curiosity + experience into a single `tick(now)` that emits actionable proposals. |

## Safety invariants preserved

- No arbitrary command execution from LLM output: this module never
  executes anything; all effects stay behind the Permission Broker.
- Destructive skills cannot be approved without an explicit approver.
- Digital twin forces `human` approval on credential / irreversible /
  `/etc/` or `/boot/` edits.
- Experience engine never fabricates lessons on noise (evidence floor
  + strategy length checks).
- Supersession is always additive: facts and lessons are marked, never
  erased.

## Deferred

- Supabase adapters for each of these stores (the identity, graph, and
  lesson schema still need migrations `0003_…` through `0005_…`; the
  in-memory stores here match the shape of those migrations).
- Integration with the voice spine so proposals can be spoken.
- UI for the Evolution Center (`apps/venom-desktop`).

## Test tally

| Round | Delta | Running total |
| --- | --- | --- |
| PR #10 (frontier) | — | 269 passed |
| +organic identity | +9 | 278 |
| +organic other 11 modules | +23 | **301 passed, 3 skipped** |
