<div align="center">

# 🕷️ VENOM AI

### Mentor de ciberseguranca com voz, integrado ao Kali Linux

**Fale em portugues. Ele observa seu terminal, explica o que acontece e te ensina a pensar como um pentester — sem executar nada por conta propria.**

![status](https://img.shields.io/badge/status-em%20desenvolvimento-orange)
![license](https://img.shields.io/badge/license-Apache%202.0-green)
![platform](https://img.shields.io/badge/plataforma-Kali%20Linux-557C94)
![engine](https://img.shields.io/badge/IA-NVIDIA%20Nemotron-76B900)

</div>

---

## O que e o VENOM

VENOM e um **mentor de ciberseguranca** que roda localmente no seu Kali Linux. Ele:

- 🎙️ **Conversa por voz em portugues do Brasil** (reconhecimento + sintese).
- 🧠 **Raciocina com NVIDIA Nemotron** (via NIM, compativel com OpenAI).
- 🖥️ **Observa o seu terminal** e entende o ciclo de vida de cada comando (digitado → enviado → executando → concluido/falhou), explica a saida e sugere o proximo passo.
- 🛡️ **Nunca executa comando gerado por IA automaticamente.** Um *broker* classifica cada acao por risco e exige confirmacao para o que muda estado, toca a rede ou e destrutivo.
- 🧑‍🏫 **Ensina de verdade:** agentes especializados (pentest, red team, blue team, Linux/Kali, redes, relatorios, coach) e uma base de conhecimento das ferramentas do Kali.
- 🧬 **Tem presenca:** uma esfera organica (simbionte) na tela que reage ao estado da aplicacao e ao audio.
- 💾 **Lembra do seu progresso** (Supabase opcional + vault Obsidian local).

> VENOM e uma ferramenta **educacional e defensiva**. Trabalha apenas com alvos autorizados e ambientes de laboratorio. Ele se recusa a auxiliar atividade ilegal ou ataque a terceiros sem autorizacao.

---

## Origem e licenca

VENOM e um **fork enxuto do [OpenUltron](https://github.com/codeWithNitish01/OpenUltron)** (Apache-2.0), que por sua vez deriva do OpenJarvis (Stanford). Reaproveitamos a base funcional — motor de inferencia NVIDIA, voz, esfera 3D, servidor, agentes — e adicionamos a camada de ciberseguranca + integracao com o terminal do Kali, alem de adaptar tudo para **pt-BR** e remover o peso morto voltado a Windows.

Os arquivos `LICENSE` e `NOTICE` sao preservados conforme a Apache-2.0. Veja [`docs/ADR-0001-fork-enxuto.md`](docs/ADR-0001-fork-enxuto.md) para as decisoes de engenharia.

---

## Requisitos

- **Kali Linux** (x86_64), microfone e (para a esfera) uma GPU ajuda.
- **Python 3.11+**, **[uv](https://docs.astral.sh/uv/)**, **Node.js 22+** (desktop/frontend).
- Uma **chave da NVIDIA** (`nvapi-…`) de https://build.nvidia.com.

## Instalacao (um comando)

```bash
git clone https://github.com/gabrielleite7/IA_Cyber.git
cd IA_Cyber
bash scripts/install_venom.sh
```

O instalador: sincroniza dependencias (`uv`), copia o perfil VENOM para `~/.openjarvis/config.toml`, instala a integracao de shell do observador no seu `~/.bashrc`, cria o `.env` e monta o vault Obsidian.

Depois, **edite o `.env`** e defina sua chave:

```bash
NIM_API_KEY=nvapi-sua-chave-aqui
NVIDIA_API_KEY=nvapi-sua-chave-aqui
```

Abra um **novo terminal** (para ativar o observador) e inicie:

```bash
bash scripts/start_venom.sh          # desktop (esfera + voz)
bash scripts/start_venom.sh --chat   # modo texto
```

---

## Como funciona (arquitetura resumida)

```
 Voz (pt-BR)          Esfera 3D (simbionte)         Terminal do Kali
   STT/TTS                 WebGL/Three.js              observador OSC 133
      │                        │                             │
      └────────────┬──────────┴───────────────┬─────────────┘
                   ▼                           ▼
            Servidor FastAPI  ◄────►  Orquestrador multi-agente
                   │                     (pentest/red/blue/linux/rede/…)
                   ▼                           │
         Motor NVIDIA Nemotron (NIM)           ▼
                                        Execution Broker
                                     (classifica risco + confirma + audita)
                   │
      ┌────────────┴─────────────┐
      ▼                          ▼
  Supabase (pgvector)       Vault Obsidian
  (historico/semantica)     (conhecimento/relatorios)
```

Detalhes em [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md).

---

## A camada de ciberseguranca (nucleo do VENOM)

Codigo em `src/ultron/venom/` — depende apenas da biblioteca padrao e tem testes unitarios:

| Modulo | Funcao |
|---|---|
| `kali/tools.py` | Base de conhecimento de 15 ferramentas (nmap, burp, wireshark, metasploit, gobuster, ffuf, nikto, john, hashcat, hydra, tcpdump, suricata, zeek, gdb, ghidra). |
| `kali/observer.py` | Observador do terminal (ciclo de vida do comando) + execucao em PTY. |
| `kali/broker.py` | Broker de execucao com classes de risco, confirmacao, allowlist, timeout e auditoria. |
| `kali/analysis.py` | Explicacao do comando + diagnostico de erro + proximos passos (pt-BR). |
| `agents/` | 8 agentes especializados + roteamento determinístico. |
| `reports/` | Gerador de relatorio Markdown (separa achado verificado de hipotese). |

Rodar os testes:

```bash
PYTHONPATH=src python -m pytest tests/venom/ -q
```

---

## Seguranca

- Segredos **so** no `.env` (fora do git). Logs e auditoria **redigem** chaves `nvapi-…`.
- O broker **nunca** executa comando de IA sozinho; acoes consequentes exigem confirmacao.
- Veja [`docs/SEGURANCA.md`](docs/SEGURANCA.md).

## Problemas comuns

Veja [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md).

## Estado do projeto

Em desenvolvimento ativo. O que ja esta implementado e verificado, e o que depende do seu hardware Kali, esta em [`docs/IMPLEMENTATION_LOG.md`](docs/IMPLEMENTATION_LOG.md).
