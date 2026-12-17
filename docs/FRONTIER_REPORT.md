# VENOM AI — Frontier-Class Intelligence Upgrade

Relatório único do terceiro grande marco: **Frontier-Class Intelligence
Upgrade (Astra-class cognitive architecture)**.

Branch: `claude/venom-frontier` · PR: único · base `main`.

---

## 1. Auditoria rápida do repositório

Pacotes existentes em `src/ultron/venom/` (do PR #8 e anteriores):
VCOS, persona, voice spine, proactive engine, orb_states, kali/* (observer,
broker, tools, investigation, knowledge, obsidian, pollers),
memory/supabase_memory, control, integration, reports, agents/*. PR #9
adicionou awareness, reasoning (12-step), realtime, desktop broker, mentor,
initiative, self_dev, personality, sensitive_auth, memory/layers, vcki/*,
presence/*.

Nada no main cobria:
- abstração de provider Nemotron Ultra/Super com roteamento
- motor de raciocínio *frontier-class* (depth adaptativa + planning
  multi-etapa + self-reflection + independent review + uncertainty)
- máquina de estados persistente de tarefas com checkpoints JSON
- helpers de compreensão de repositório (SE agent core)
- harness de avaliação determinístico

Este PR entrega todos os cinco pacotes, stdlib-only, sem tocar código
funcional pré-existente.

## 2. Arquitetura implementada

```
                        ┌─────────────────────────────────────┐
                        │     VCOS (existente — intocado)     │
                        └─────────────────┬───────────────────┘
                                          │
          ┌───────────────────────────────┼───────────────────────────────┐
          │                               │                               │
   ┌──────▼──────────┐           ┌────────▼─────────┐           ┌────────▼──────────┐
   │  ModelRouter    │           │  FrontierOrch.   │           │ CognitiveOrch.    │
   │  Ultra / Super  │           │  depth+plan+rev  │           │  tasks + JSON     │
   │  + MetricsLedger│           │  + uncertainty   │           │  + checkpoints    │
   └──────┬──────────┘           └────────┬─────────┘           └────────┬──────────┘
          │                               │                              │
          │                     ┌─────────┼───────────┐                  │
          │                     │         │           │                  │
          │              ┌──────▼──┐ ┌────▼────┐ ┌────▼─────┐     ┌──────▼──────────┐
          │              │ Planner │ │Reflect. │ │Reviewer  │     │ RepoProfile     │
          │              └─────────┘ └─────────┘ └──────────┘     │ Workflow 11-step│
          │                                                       └─────────────────┘
          │
          │
   ┌──────▼──────────┐
   │ BenchmarkRunner │
   │ 9 tasks x 6 cat │
   └─────────────────┘
```

## 3. Arquivos novos

```
src/ultron/venom/models/
├── __init__.py
├── provider.py        # ModelTier, ModelInfo, ModelRequest/Response, Protocol
├── router.py          # heurísticas determinísticas + fallback Ultra→Super
└── metrics.py         # ledger append-only + summary agregado

src/ultron/venom/frontier/
├── __init__.py
├── depth.py           # 4 níveis (SHALLOW/STANDARD/DEEP/CRITICAL)
├── planner.py         # PlanDocument + execution_order topológica
├── reflection.py      # 6 lentes (CORRECTNESS → VERIFIABILITY)
├── reviewer.py        # IndependentReviewer (confrontacional)
├── uncertainty.py     # EvidenceLedger com disclose()
└── orchestrator.py    # une tudo + 9 estados + disclosure

src/ultron/venom/tasks.py          # CognitiveOrchestrator (10 estados persistentes)
src/ultron/venom/software_eng.py   # inspect_repo + navigate + stack trace + workflow 11
src/ultron/venom/evaluation.py     # BenchmarkRunner + 9 tarefas default
```

## 4. Tests novos

```
tests/venom/test_models_router.py            7 tests
tests/venom/test_frontier_depth.py           5 tests
tests/venom/test_frontier_planner.py         4 tests
tests/venom/test_frontier_reflection.py      5 tests
tests/venom/test_frontier_reviewer.py        5 tests
tests/venom/test_frontier_uncertainty.py     6 tests
tests/venom/test_frontier_orchestrator.py    5 tests
tests/venom/test_tasks.py                    7 tests
tests/venom/test_software_eng.py             6 tests
tests/venom/test_evaluation.py               3 tests
```

**Total: 269 passed, 3 skipped** (os 3 skipped seguem exigindo FastAPI/ML).

## 5. Comportamento de roteamento

Score deterministic baseado em sinais em cascata:

| Sinal                     | Condição                                               | Peso |
|---------------------------|--------------------------------------------------------|------|
| EXPLICIT_HINT             | `request.tier_hint` presente e disponível              | ∞    |
| LONG_PROMPT               | combinado ≥ 2000 chars                                 | +1   |
| MANY_MESSAGES             | ≥ 8 mensagens no turno                                 | +1   |
| TOOL_USE                  | `request.tools` não vazio                              | +1   |
| CODE_IN_INPUT             | contém ```                                             | +1   |
| PLANNING_VERB             | planeja/implement/design/debug/refactor/investigar/…   | +1   |
| INVESTIGATION             | pentest/red team/blue team/cve/vulnerabilidade/…       | +1   |

**ULTRA** quando `score ≥ 2`, caso contrário **SUPER**. Fallback apenas
Ultra→Super em falha; nunca Super→Ultra silenciosamente (controle de custo).

## 6. Profundidade de raciocínio

| Depth      | Plano | Reflection | Review | Uso típico                                |
|------------|:-----:|:----------:|:------:|-------------------------------------------|
| SHALLOW    |  ✓    |     ×      |   ×    | classificação, lookup curto               |
| STANDARD   |  ✓    |     ×      |   ×    | geração/explicação padrão                 |
| DEEP       |  ✓    |     ✓      |   ×    | investigação, refactor, arquitetura       |
| CRITICAL   |  ✓    |     ✓      |   ✓    | produção, exploit, delete/drop, migrations |

Reviewer bloqueador rejeita a tarefa (status `REJECTED`); major pede
`NEEDS_REVIEW`; nit vira `COMPLETED` com nota.

## 7. Máquina de estados de tarefas

```
CREATED → UNDERSTANDING → PLANNING → RESEARCHING → EXECUTING →
          VALIDATING → RECOVERING → COMPLETED
                                 → FAILED | CANCELLED
```

- Cada transição registra `Checkpoint` com payload JSON.
- Deadline por tarefa; excedido vira FAILED.
- Retry budget por estado (default 3); excedido vira FAILED.
- `Task.to_json()` / `Task.from_json()` → sobrevive a restart do processo.
- Cancelamento é cooperativo: `cancel_requested=True`; a próxima
  `transition` força `CANCELLED`.

## 8. Software Engineering helpers

- `inspect_repo(path)` percorre a árvore, conta linguagens, ranqueia os 20
  maiores módulos, detecta `pyproject.toml`, `README`, pastas de teste.
- `navigate_module(path, needle)` grep rápido por nome ou corpo.
- `summarise_stack_trace(text, project_root=...)` localiza o frame dentro
  do projeto como hotspot; sinaliza quando só há frames de terceiros.
- `SoftwareEngineeringWorkflow` força as 11 etapas (repo_inspection,
  requirement_analysis, architecture_assessment, implementation_planning,
  code_modification, static_analysis, unit_testing, integration_testing,
  security_review, independent_review, final_report) — `is_complete()`
  exige todas em `ok` ou `skipped`.

## 9. Benchmark harness

9 tarefas cobrindo as 6 categorias do spec (reasoning, programming,
cybersecurity, autonomy, memory, self_correction). Scorers são substring
ou regex — sem LLM-judge, sem seed aleatória, CI-friendly. Aggregates
por configuração produzem:

- `mean_score`
- `pass_rate` (score ≥ 0.5)
- `latency_p50_ms` / `p95_ms`
- `total_input_tokens` / `total_output_tokens`
- `by_category` (média por categoria)

Base para comparar Ultra-only / Super-only / router / stack completo.

## 10. Uncertainty / disclosure

`UncertaintyLedger` armazena `EvidenceItem(kind ∈ {FACT, ASSUMPTION,
HYPOTHESIS, UNKNOWN}, statement, source)`. Regras:
- FACT exige `source` (verificação local, URL, memory id).
- `has_uncertain()` true se há HYPOTHESIS/UNKNOWN.
- `disclose()` devolve texto pt-BR anexado à resposta pelo orchestrator
  quando a confiança não é total — jamais apresenta hipótese como fato.

## 11. Segurança preservada

- Nenhum módulo pré-existente foi alterado.
- `DesktopBroker` (PR #9) continua gatekeeper único para execução.
- `SensitiveAuth` (PR #9) ainda exige segundo fator para ops sensíveis.
- Nenhum segredo hardcoded, nenhum provider HTTP incluído — apenas
  Protocols. O binding NIM/OpenAI-compat fica para o Kali.
- Reviewer bloqueia padrões perigosos (`eval(`, `exec(`, `shell=True`)
  antes do código chegar ao usuário.

## 12. Resultados dos testes

```
PYTHONPATH=src python3 -m pytest tests/venom/ -q --noconftest -p no:cacheprovider
269 passed, 3 skipped in 1.40s
```

Aumento: 216 → 269 (+53 testes novos nesta rodada).

## 13. Limitações conhecidas

- ModelRouter heurístico é determinístico mas simplificado — a decisão
  final entre Ultra e Super virá do ledger histórico após algumas
  semanas de uso real.
- Planner/Reflector/Reviewer default são determinísticos (sem LLM). No
  Kali, a função injetada deve chamar o ModelRouter.
- Benchmark atual tem 9 tarefas. Expandir para 50+ é um passo
  separado, pensado para rodar no Kali com a provedora real.

## 14. Instalação / deployment no Kali

```bash
git fetch origin claude/venom-frontier
git checkout claude/venom-frontier
PYTHONPATH=src pytest tests/venom/     # 269 passed, 3 skipped
```

Quando a chave NIM estiver configurada, criar
`src/ultron/server/model_client.py` implementando `ModelProvider` e
injetar o router em `vcos.py`. Essa integração é o próximo PR.

## 15. Próximas prioridades recomendadas

1. **HTTP binding real** para Nemotron Ultra/Super (httpx + streaming).
2. **FrontierOrchestrator wiring** no `/venom/chat` por trás de VCOS.
3. **Supabase persistence** dos `Task.to_dict()` para resumability real.
4. **Benchmark expansion** para 50+ tarefas com dataset público.
5. **AT-SPI adapter** para alimentar `AwarenessEngine` do Kali.
6. **Frontend Tauri + Three.js** (`apps/venom-desktop/`).

Nada do que está no main foi alterado; cada próximo passo pode ser um PR
independente.
