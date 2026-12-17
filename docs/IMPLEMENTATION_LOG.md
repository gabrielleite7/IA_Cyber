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
- 🟡 Peso morto acoplado (pilot/mining/twitter_channel) **desativado por perfil** — remocao fisica e follow-up (ADR-0001 §3).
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

## Fase E — Voz 🟡
- ✅ Perfil define `[speech] language = "pt"`; pilha de voz herdada do OpenUltron (faster-whisper/kokoro).
- 🟡 **TEST 3** (falar pt-BR e ouvir resposta): exige microfone/audio do Kali.
- ⬜ Wake word "Venom" (hoje "Ultron"): precisa de modelo openWakeWord treinado.
- ⬜ Trocar STT `tiny.en` → modelo multilingue para pt-BR (ajuste em `ultron_desktop.py`).

## Fase F — Esfera simbionte (visual) ✅ (render verificado)
- ✅ Novo renderer Three.js/WebGL `frontend/src/lib/venomSymbiote.ts`: esfera preta
  glossy com displacement por ruido simplex 3D, normais analiticas (superficie
  liquida), tentaculos, fresnel colorido por estado e reatividade a audio.
- ✅ Reusa a maquina de estados existente (`orbStates.ts`) — nao a reescreve.
- ✅ **TEST 2 verificado por render headless** (Chromium/WebGL): 5 estados
  (idle/listen/thinking/speak/error) em `assets/venom-orb-states.png`; preview
  standalone em `frontend/dev/venom-orb-preview.html`.
- ⬜ Integrar o componente ao HUD/Tauri e ao nivel de audio ao vivo (follow-up).

## Fase G — Memoria 🟢
- ✅ Estrutura do vault Obsidian criada pelo instalador (00-PERFIL … 09-INTELLIGENCE).
- ✅ Migrations Supabase dedicadas ao VENOM: `supabase/migrations/0001_venom_memory.sql`
  (sessions, messages, findings, commands; RLS habilitado).
- ✅ Cliente de memoria stdlib-only (`src/ultron/venom/memory/supabase_memory.py`,
  PostgREST via urllib, graceful no-op sem credenciais; chave nunca logada).
- 🟡 **TEST 9/10/11**: cliente + schema prontos; conexao exige projeto/credenciais no Kali.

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

## Fase J — Validacao 🟡
- ✅ 45 testes unitarios da camada VENOM passando aqui (2 de rota pulam sem FastAPI).
- 🟡 Suite completa do OpenUltron: exige o stack pesado (nao instalado neste container).
- 🟡 Testes de aceitacao dependentes de hardware: rodam no seu Kali.

## Testes de aceitacao (1–14)
| # | Descricao | Status |
|---|---|---|
| 1 | App inicia no Kali | 🟡 scripts prontos; validar no Kali |
| 2 | Esfera renderiza e reage | ✅ render headless (5 estados) |
| 3 | Falar pt-BR / resposta falada | 🟡 exige microfone |
| 4 | Nemotron responde pelo backend | 🟡 wiring pronto; exige chave+rede |
| 5 | Pergunta de ciberseguranca respondida | 🟡 agentes+KB prontos; resposta viva exige Nemotron |
| 6 | Observador reconhece comando + captura saida | ✅ |
| 7 | Explica comando + proximos passos | ✅ |
| 8 | Broker aplica regras de permissao | ✅ |
| 9 | Supabase armazena/recupera | 🟡 cliente+schema prontos; exige projeto/credenciais |
| 10 | Notas Obsidian criar/recuperar | 🟡 vault criado; sync e follow-up |
| 11 | Motor de aprendizagem lembra exercicio | 🟡 base presente |
| 12 | Relatorio Markdown estruturado | ✅ |
| 13 | Recupera de falha de rede/credencial | 🟡 broker/engine tratam erros; validar e2e |
| 14 | Instalar e iniciar por comandos documentados | 🟡 scripts prontos; validar no Kali |
