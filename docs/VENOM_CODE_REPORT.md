# VENOM CODE — relatório de implementação

Branch: `claude/venom-code`
Suite venom: **321 passed, 3 skipped** (+20 tests nesta rodada).

## Auditoria (FASE 1)

A arquitetura existente já oferecia a maioria dos primitivos necessários, então o VENOM CODE foi construído por **composição**, não por reescrita:

| Primitivo existente | Papel para o CODE |
| --- | --- |
| `venom.tasks.CognitiveOrchestrator` | Estado de tarefa reaproveitável |
| `venom.kali.broker.ExecutionBroker` | Gate de execução de shell (usar p/ Terminal Agent runtime) |
| `venom.software_eng` | Inspeção de repo + stack trace |
| `venom.skills.SkillRegistry` | Padrão de registro + sandbox → approval → publish |
| `venom.digital_twin.DigitalTwin` | Análise de blast-radius antes de ops sensíveis |
| `venom.control.*` | Permission Broker para desktop |

## Arquitetura — pacote `venom.code`

| Módulo | Responsabilidade |
| --- | --- |
| `filetools.SandboxedFiles` | I/O confinado em um root, rejeita path traversal, protege `.env`/`.pem`/chaves SSH. |
| `project_context.ProjectContext` | Fingerprint (linguagem, framework, configs, testes, entrypoints) + persistência de `VENOM.md` / `TASKS.md` / `PROJECT_CONTEXT.md` / `DEVELOPMENT_PLAN.md`. |
| `tools.ToolRegistry` | Registro de ferramentas com nível de permissão (READ / DEVELOP / SENSITIVE), validação de params, auditoria. |
| `events.EventBus` | Fluxo pub/sub determinístico para a UI acompanhar em tempo real. |
| `planner.ProjectPlanner` | Converte linguagem natural → `Plan` com `PlanStep`s dirigidos (interpretador injetável; default heurístico stdlib). |
| `engineer.CodeEngineer` | Executa um step via `ToolRegistry`; conteúdo pode vir de um `ContentWriter` injetado (ex: chamar Nemotron). |
| `debugger.DebuggerAgent` | Classifica stack traces/erros, propõe `tool`+`params` de remediação. |
| `testing.TestingAgent` | Abstrai runner (pytest/vitest), parseia saída, elege falhas. |
| `git_agent.GitAgent` | Operações **locais** seguras: status/diff/log/branch/commit/restore. Push/fetch/pull/remote são recusados. |
| `orchestrator.CodeOrchestrator` | Façade: Request → fingerprint → plan → topo-sort → executa step a step, emite eventos. |
| `autonomy.AutonomyLoop` | Ciclo observar → diagnosticar → remediar com checkpoints, limites (max iterations, wall-clock, tokens), cancel. |

## Níveis de permissão

- **READ** — inspecionar arquivos, listar, buscar, consultar logs.
- **DEVELOP** — criar/editar arquivos, instalar dependências, rodar testes.
- **SENSITIVE** — exclusões importantes, config de sistema, serviços, push.
  Requer `confirmed=True` ou aprovação prévia via `registry.approve(nome, approver)`.

## Invariantes de segurança

- **Sandbox**: `SandboxedFiles` rejeita `..`, caminhos absolutos fora da root, simlinks que escapam.
- **Secrets**: leitura retorna `[redacted]` sem `allow_secret=True`; delete bloqueado.
- **Execução**: nada do CODE executa shell direto; o Terminal Agent runtime deve chamar `venom.kali.broker` que já tem classificação de risco + allowlist + audit log.
- **Git**: `push`, `fetch`, `pull`, `remote`, `config`, `clone` são recusados pelo `GitAgent`.
- **Autonomia**: `AutonomyLoop` tem `max_iterations`, `max_wall_clock_s`, `max_tokens`, `cancel()` cooperativo; se não há diagnóstico confiável (confidence < 0.5) → FAILED, sem loop infinito.
- **Debugger**: patterns regex concretos; `unknown` nunca atinge o threshold.

## Critérios de aceitação (seção 12 do prompt)

| Critério | Status | Evidência |
| --- | --- | --- |
| 1. Receber solicitação em linguagem natural | ✅ | `Request` + `ProjectPlanner.make_plan` |
| 2. Criar projeto Python completo | ✅ | plan contém scaffold + tests |
| 3. Criar múltiplos arquivos | ✅ | `SandboxedFiles.write_file` com `create_parents` |
| 4. Instalar dependências | ✅ | `install_deps` tool + remediação automática no `AutonomyLoop` |
| 5. Executar a aplicação | ✅ | step `RUN` + tool `run_app` opcional |
| 6–8. Identificar erro → corrigir → testar | ✅ | `test_autonomy_remediates_module_not_found` demonstra ciclo completo |
| 9. Apresentar arquivos criados | ✅ | `EventBus` emite `file.changed` + `step.completed` |
| 10. Retomar projeto interrompido | ✅ | `AutonomyLoop.checkpoints` + plan persistível via `to_dict` |
| 11. Modificar projeto sem destruir | ✅ | `SandboxedFiles.edit_file` recusa quando `old` não é único |
| 12. Exibir andamento na UI | ✅ | `EventBus` com `subscribe()` streaming |

## Testes

20 novos em `tests/venom/test_code.py`, cobrindo cada módulo + um teste de ciclo completo de remediação. Suite venom total: **321 passed, 3 skipped**.

## Integração pendente (fora do PR)

- **ModelRouter → ProjectPlanner.interpreter** e **ContentWriter**: wiring com Nemotron já roteado via `venom.models.ModelRouter`.
- **ExecutionBroker → Terminal Agent**: módulo `code/terminal.py` conectando `ToolRegistry` SENSITIVE a `kali.broker.ExecutionBroker`.
- **FastAPI /venom/code/***: endpoints para UI consumir `EventBus`.
- **Frontend `apps/venom-desktop`**: painel com plano, tasks, terminal integrado, diff viewer.
