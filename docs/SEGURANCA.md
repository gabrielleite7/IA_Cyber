# VENOM AI — Seguranca

VENOM e uma ferramenta de ciberseguranca; ele proprio segue seguranca por design.

## Credenciais e segredos
- Chaves (NVIDIA `nvapi-…`, Supabase, etc.) **somente** no `.env`, fora do git
  (`.gitignore`). Use `.env.example` como modelo — ele nunca contem segredo real.
- Logs estruturados e o log de auditoria do broker **redigem** padroes de
  segredo (`nvapi-…`, `Bearer …`, `api_key=`, JWT `eyJ…`).
- Nunca cole segredos em comandos/chat; o broker marca comandos com segredo em
  texto claro.

> Se uma chave vazar (ex.: colada em chat/historico), **revogue e rotacione** em
> https://build.nvidia.com. O codigo nunca embute a chave.

## Execution Broker — execucao controlada
Toda acao de shell passa por classificacao de risco antes de rodar:

| Classe | Exemplo | Politica padrao |
|---|---|---|
| `read_only` | `ls`, `nmap -sL`, `cat` | roda sem confirmacao |
| `low_impact` | `john`, `hashcat` (offline) | roda; auditado |
| `state_changing` | `apt install`, `cp`, `systemctl` | **exige confirmacao** |
| `network_active` | `nmap`, `gobuster`, `hydra` | **exige confirmacao** |
| `destructive` | `rm -rf`, `mkfs`, fork bomb | **bloqueado** sem confirmacao explicita |

Garantias:
- VENOM **nunca** executa comando gerado por IA automaticamente.
- Allowlist opcional de binarios; binario desconhecido e tratado como alteracao
  de estado (conservador).
- Timeout por comando; auditoria append-only (JSONL) de tudo.

## Observacao do terminal
- O observador so **le** o fluxo do terminal (marcadores OSC 133). Ele distingue
  comando **digitado** de **executado** e nunca trata um comando apenas digitado
  como executado.

## Escopo e etica
- Operar apenas em **alvos autorizados** e laboratorios. Os prompts dos agentes
  recusam auxilio a atividade ilegal, ataque a terceiros sem autorizacao e
  evasao de deteccao com fim malicioso.
- Relatorios separam **achado verificado** de **hipotese**; VENOM nao inventa
  resultados.

## Dados
- Microfone/áudio processados localmente por padrao (pilha herdada do OpenUltron).
- Supabase (quando usado) com RLS; nao armazene segredos no vault de conhecimento.

## Boas praticas de deploy
- Rode como usuario sem privilegio; use `sudo` so quando a tarefa exigir.
- Mantenha `VENOM_REQUIRE_CONFIRMATION=true`.
- Revise o log de auditoria (`VENOM_AUDIT_LOG`) periodicamente.
