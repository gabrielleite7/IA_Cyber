# VENOM — Voz (pt-BR) e wake word "Venom"

Como a voz funciona no VENOM e como ajustar no Kali.

## Interface web (HUD)

Arquivo: `frontend/src/pages/UltronPage.tsx`.

- **Idioma padrão:** `pt-BR` (`DEFAULTS.lang`). Troque em *Configurações → Language you speak*.
- **STT no navegador:** usa a Web Speech API com `recognition.lang = settings.lang`
  (pt-BR). Em navegadores sem suporte, cai para o Whisper local do backend.
- **Wake word:** padrão **ligada** (`DEFAULTS.wakeWord = true`). Diga **"Venom"**
  para iniciar; perguntas seguidas dentro de 30 s dispensam a palavra.
  O casamento é por regex tolerante a erros de STT (en + pt-BR):
  `venom, venon, vênom, benom, ve nom, ...`.
- **TTS:** seleciona uma voz `pt-BR` do navegador (Edge/Chrome trazem vozes
  neurais "Natural"); `u.lang = 'pt-BR'`.
- **Persona falada:** identidade VENOM em pt-BR (mentor de cibersegurança),
  nunca cita nome de modelo/NVIDIA.

## Daemon de desktop (sempre ouvindo)

Arquivo: `src/ultron/ultron_desktop.py`.

A wake word offline usa um Whisper pequeno para transcrever o início de cada
rajada de fala e casa a palavra por regex. Para pt-BR usa modelos
**multilíngues** (`tiny` + `base`), não os `.en` (que só entendem inglês).

Variáveis de ambiente (todas opcionais, com padrão pt):

| Variável | Padrão | Função |
|---|---|---|
| `VENOM_SPEECH_LANG` | `pt` | idioma do STT do daemon |
| `VENOM_DESKTOP_STT` | `base` (pt) / `base.en` (en) | modelo Whisper principal; use `small` para mais precisão (~4x mais lento) |
| `VENOM_STT_HOTWORDS` | — | termos extras para o STT priorizar |

Config do backend: `configs/venom/config.toml` → `[speech] language = "pt"`.

## Melhorando a detecção de "Venom" (opcional, no Kali)

A abordagem atual (Whisper tiny + regex) funciona sem treino, mas pode disparar
em palavras parecidas. Para uma wake word dedicada e mais robusta:

1. **openWakeWord** — treine um modelo "venom" com áudios seus (requer
   gravações + GPU/CPU no Kali). Depois aponte o detector para o `.onnx`/`.tflite`.
2. **Ajuste do regex** — adicione as grafias que o seu STT produz para a sua voz
   em `_VENOM` (`src/ultron/ultron_desktop.py`) e no HUD (`WAKE` em `UltronPage.tsx`).

> Ainda não treinei um modelo openWakeWord dedicado: isso depende de gravações da
> sua voz e de rodar o treino no seu hardware. A rota atual (Whisper + regex) já
> funciona offline e é a recomendada para começar.

## Checklist de validação no Kali

```bash
# daemon: self-check dos regexes (sem microfone/tray)
PYTHONPATH=src python src/ultron/ultron_desktop.py --check
```

- Abra o HUD, confirme o idioma pt-BR e a esfera simbionte.
- Diga "Venom, faça um scan de portas" e verifique a transcrição + resposta falada em pt-BR.
