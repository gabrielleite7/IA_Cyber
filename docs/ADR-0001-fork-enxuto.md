# ADR-0001 — Fork enxuto do OpenUltron para VENOM

- **Status:** Aceito
- **Data:** 2026-12-17
- **Contexto de linguagem:** engenharia em ingles, produto em pt-BR.

## Contexto

O objetivo e transformar o **OpenUltron** (framework Apache-2.0, ~2260 arquivos,
voltado a Windows) em **VENOM AI**, um mentor de ciberseguranca para **Kali Linux**
com voz em pt-BR e NVIDIA Nemotron.

O OpenUltron ja traz, funcionando: motor de inferencia NVIDIA (`engine/nim.py`,
endpoint `integrate.api.nvidia.com`), pilha de voz (STT faster-whisper; TTS
kokoro/elevenlabs/cartesia; Voice ID), uma esfera 3D em Three.js, servidor
FastAPI, desktop Tauri, agentes e skills. Mas tambem carrega peso morto para o
alvo Kali: controle de mouse (Pilot), mineracao, bot de Twitter e deploy Windows.

## Decisao

**Fork enxuto:** importar o OpenUltron como base, remover o peso morto isolado,
**reconfigurar** para Nemotron/pt-BR/Kali e **adicionar** uma camada nova de
ciberseguranca + terminal. Decisoes especificas:

1. **Nao renomear o pacote Python `ultron` → `venom`.** Renomear em ~1483
   arquivos quebraria um codigo que funciona, por ganho puramente cosmetico.
   A **identidade** (nome, wake word, voz, UI, prompts, persona) vira VENOM; o
   pacote interno permanece `ultron`. A camada nova fica em `src/ultron/venom/`.

2. **Camada de ciberseguranca isolada e sem dependencias pesadas.**
   `src/ultron/venom/` usa apenas a biblioteca padrao, para ser importavel e
   testavel sem o stack de ML/voz. A integracao com o motor base e feita por um
   adaptador com import tardio (`integration.py`).

3. **Remocao vs. desativacao do peso morto.** Arvores **isoladas** (nada em
   `src/` as importa) foram **removidas**: `examples/twitter_bot`,
   `deploy/windows`, `deploy/launchd`, `Start Ultron.cmd`, o binario Apple
   `ollama-aarch64-apple-darwin` (74 MB) e as midias de demonstracao do Ultron.
   Modulos **acoplados ao cerebro** (`pilot_*`, `mining`, `channels/twitter_channel`)
   NAO foram deletados porque `server/ultron_brain.py` e `engine/_discovery.py`
   os importam; deleta-los quebraria o servidor. Eles ficam **desativados pelo
   perfil VENOM** e documentados; a remocao fisica e um follow-up que exige
   desacoplar os imports do cerebro.

4. **Configuracao por perfil, nao por reescrita.** O OpenUltron carrega
   `~/.openjarvis/config.toml` sobre defaults. VENOM entrega um perfil
   (`configs/venom/config.toml`: engine=nim, modelo Nemotron, `[speech] language=pt`)
   e uma persona pt-BR, instalados pelo `scripts/install_venom.sh`.

## Consequencias

- **Positivo:** reaproveita toda a maquinaria pesada ja testada; entrega rapida
  do valor novo (terminal Kali, agentes de ciberseguranca); base importavel e
  testavel sem ML.
- **Negativo / divida tecnica:** modulos Windows acoplados continuam na arvore
  (desativados). O pacote interno chamado `ultron` pode confundir quem le pela
  primeira vez — mitigado por este ADR e pelo README.
- **Follow-up:** desacoplar e remover `pilot_*`/`mining` do cerebro; treinar um
  modelo de wake word "Venom"; trocar o STT para modelo multilingue pt-BR;
  reskin da esfera para o simbionte; migrations Supabase dedicadas.
