# VENOM AI — Setup da memoria Supabase (TEST 9)

Este guia liga a camada VENOM ao projeto Supabase provisionado para o
operador do repositorio. **Faca uma vez, no Kali.**

## 1. Projeto provisionado

| Campo | Valor |
|---|---|
| Nome | `venom-ai` |
| Regiao | `sa-east-1` (Sao Paulo) |
| URL | `https://puirseeelwcwvsttcbbe.supabase.co` |
| anon key (publica, RLS bloqueia) | `sb_publishable_exYRFedzVCYZU4gFjAKN_g_2UCRwkuD` |

A migration `supabase/migrations/0001_venom_memory.sql` ja foi aplicada
(tabelas `venom_sessions`, `venom_messages`, `venom_findings`,
`venom_commands`, todas com RLS habilitado). Os tipos TypeScript
correspondentes estao em `supabase/types/venom_memory.ts`.

## 2. Pegar a `service-role` key

A VENOM roda local no seu Kali e grava com a **service-role key**, que
bypassa o RLS. Nunca commite essa chave.

1. Abra https://supabase.com/dashboard/project/puirseeelwcwvsttcbbe/settings/api
2. Copie o valor **service_role** (nao a anon).

## 3. Preencher o `.env` no Kali

```bash
cd ~/IA_Cyber
cp -n .env.example .env
```

Edite o `.env` e descomente/preencha:

```bash
VENOM_SUPABASE_URL=https://puirseeelwcwvsttcbbe.supabase.co
VENOM_SUPABASE_KEY=<service_role>   # da pagina do passo 2
```

Opcional (fallback padrao do codigo):

```bash
SUPABASE_URL=https://puirseeelwcwvsttcbbe.supabase.co
SUPABASE_SERVICE_ROLE_KEY=<service_role>
```

## 4. Validar end-to-end (TEST 9)

Com o servidor VENOM rodando (`bash scripts/start_venom.sh --chat`):

```bash
# 1) Cria sessao + grava mensagem (devolve session_id)
curl -s http://127.0.0.1:8000/venom/chat \
  -H 'content-type: application/json' \
  -d '{"message":"ola venom"}' | jq

# 2) Recupera o historico
SID=<id devolvido acima>
curl -s http://127.0.0.1:8000/venom/sessions/$SID/messages | jq
curl -s http://127.0.0.1:8000/venom/sessions/$SID/findings | jq
```

Se a resposta trouxer as mensagens persistidas, **TEST 9 passou**.

## 5. Observabilidade rapida

Rodar no painel SQL do Supabase:

```sql
select count(*) from public.venom_sessions;
select count(*) from public.venom_messages;
select count(*) from public.venom_findings;
select count(*) from public.venom_commands;
```

## 6. Troubleshooting

- **401/403 nas chamadas:** chave errada (usou anon em vez de
  service-role) ou projeto pausado. Valide na pagina do dashboard.
- **Timeout:** regiao distante / rede do Kali. A VENOM cai em modo
  no-op (grava em arquivo local) e nao quebra o chat.
- **Chave vazou:** gere uma nova em
  Settings -> API -> **Reset service_role key** e atualize o `.env`.
