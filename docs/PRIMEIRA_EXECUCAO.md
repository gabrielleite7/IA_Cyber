# VENOM AI — Primeira execução no Kali (install → voz → orb → memória)

Roteiro único, de ponta a ponta, para rodar o VENOM no seu Kali físico.
Tempo estimado: ~15–30 min (a 1ª sincronização de dependências é a parte lenta).

> Legenda: 🖥️ roda no **terminal do Kali**. Tudo offline por padrão, exceto o
> motor Nemotron (precisa da chave NVIDIA + internet).

---

## 0. Pré-requisitos (🖥️)

```bash
sudo apt update
sudo apt install -y git python3 python3-venv portaudio19-dev curl
```

`portaudio19-dev` é necessário para o microfone (sounddevice). Câmera/alto-falante
já são do seu notebook.

---

## 1. Clonar o projeto (🖥️)

```bash
git clone -b claude/admiring-pasteur-1j0nf9 https://github.com/gabrielleite7/IA_Cyber.git
cd IA_Cyber
```

---

## 2. Instalar (🖥️)

```bash
bash scripts/install_venom.sh
```

O instalador é idempotente e faz: instala `uv`, `uv sync` das dependências,
copia o perfil VENOM para `~/.openjarvis/config.toml`, instala a integração de
shell (observador de terminal) no seu `.bashrc`, cria o vault Obsidian e gera um
`.env` a partir do exemplo.

---

## 3. Configurar o `.env` (🖥️ — passo manual)

O `.env` **nunca** é versionado (segredos). Edite e preencha a chave NVIDIA:

```bash
nano .env
```

Preencha (use a mesma chave `nvapi-…` nas duas linhas):

```bash
NIM_API_KEY=nvapi-SUA_CHAVE
NVIDIA_API_KEY=nvapi-SUA_CHAVE
NIM_HOST=https://integrate.api.nvidia.com
VENOM_SPEECH_LANG=pt
```

> A chave você já tem (eu te passei no chat). Guarde-a só aqui, no `.env` do Kali.

---

## 4. Verificar a instalação (🖥️)

```bash
uv run ultron doctor
```

Resolva o que aparecer em vermelho. Avisos amarelos sobre recursos opcionais
(Supabase, provedores alternativos) podem ser ignorados por ora.

---

## 5. Subir a interface — orb + voz (🖥️)

```bash
bash scripts/start_venom.sh          # modo GUI (desktop: orb simbionte + voz)
# ou, modo texto:
bash scripts/start_venom.sh --chat
```

- **Orb simbionte** (esfera orgânica preta) é o look padrão e reage ao estado e
  ao áudio ao vivo. Para alternar o visual: *Configurações → Core*.
- **Voz pt-BR** vem ligada. Diga **"Venom"** para acionar (a wake word). Perguntas
  seguidas dentro de 30 s dispensam a palavra. Troca de idioma e voz em
  *Configurações*.

### Checagem rápida da wake word (sem microfone/tray)

```bash
PYTHONPATH=src python src/ultron/ultron_desktop.py --check
```

---

## 6. Memória Supabase (🖥️ — opcional, passo manual)

Sem Supabase o VENOM funciona normalmente (memória vira no-op). Para ativar a
persistência de sessões, mensagens, findings e auditoria de comandos:

1. Crie um projeto em https://supabase.com e pegue a **URL** e a **service-role key**.
2. Aplique o schema (uma vez):

```bash
# via psql
psql "postgresql://postgres:<SENHA>@db.<REF>.supabase.co:5432/postgres" \
  -f supabase/migrations/0001_venom_memory.sql
# ou cole o conteúdo do arquivo no SQL Editor do painel Supabase
```

3. Adicione ao `.env` e reinicie:

```bash
VENOM_SUPABASE_URL=https://xxxx.supabase.co
VENOM_SUPABASE_KEY=<service-role-key>
```

A partir daí `/venom/chat`, `/venom/broker/run` e `/venom/report` gravam
automaticamente; recupere com `GET /venom/sessions/{id}/messages` e `/findings`.

---

## 7. Testar a camada de cibersegurança (🖥️)

```bash
PYTHONPATH=src python scripts/demo_venom.py      # fluxo completo offline
PYTHONPATH=src python -m pytest tests/venom/ -q  # 48 testes (3 de rota precisam de FastAPI)
```

Com o servidor no ar (`ultron gui`), as rotas VENOM ficam em `/venom/*`
(ex.: `curl localhost:PORTA/venom/health`).

---

## Observações de segurança

- O broker **nunca** executa comando gerado pela IA sem confirmação explícita;
  destrutivos são bloqueados. Auditoria em `venom_audit.jsonl`.
- Use apenas em alvos autorizados (laboratório/escopo seu).
- O `.env` e o log de auditoria estão no `.gitignore` — não os versione.
