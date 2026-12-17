# VENOM — Controle de tela e mouse no Linux ("JARVIS")

Port nativo para Linux do que antes era só Windows: o VENOM **vê a tela**,
**move o mouse, clica e digita**, e pode **preencher questionários** lendo as
perguntas na tela. Com freios: confirma passos sensíveis e para se você mexer o
mouse.

> Requer **sessão gráfica X11** (Xorg). Wayland não aceita xdotool/pyautogui —
> troque para Xorg no login, ou use `ydotool` (não incluído).

## Como funciona

Loop `perceber → decidir → confirmar → agir` (`src/ultron/venom/control/`):

1. **Perceber** — captura a tela (`mss`→Pillow→`scrot`→ImageMagick) e lê o texto
   com OCR (`tesseract`, pt+en).
2. **Decidir** — o Nemotron recebe o objetivo + o texto da tela e responde **um**
   comando por vez (gramática JARVIS: `open/click/type/press/scroll/point/…`).
3. **Confirmar** — ações sensíveis (enviar, pagar, excluir, senha, login) exigem
   seu "sim". Mover o mouse aborta o run.
4. **Agir** — localiza o controle pelo texto (OCR) e clica/digita; registra tudo
   num log de auditoria JSONL.

É o mesmo princípio do broker de comandos: **nunca age sozinho em passo sensível**.

## Instalação (no Kali)

O `scripts/install_venom.sh` já instala os extras quando roda no Linux. Manual:

```bash
# libs Python
uv sync --extra control
# pacotes de sistema
sudo apt install -y tesseract-ocr tesseract-ocr-por scrot xdotool
```

Confirme o que está disponível:

```bash
PYTHONPATH=src python -m ultron.venom.control --check
```

## Uso

### Pela linha de comando (interativo)

```bash
PYTHONPATH=src python -m ultron.venom.control "abra o firefox e pesquise nmap cheat sheet"
```

Ele confirma cada passo sensível no terminal; mova o mouse para parar.

### Pela API (servidor VENOM)

| Rota | O que faz | Segurança |
|---|---|---|
| `GET /venom/control/capabilities` | o que a máquina pode ver/fazer | leitura |
| `POST /venom/control/screenshot` | PNG da tela (base64) | leitura |
| `GET /venom/control/read` | texto da tela (OCR) | leitura |
| `POST /venom/control/locate` | acha um alvo por texto → coords | leitura |
| `POST /venom/control/actuate` | 1 ação (move/click/type/…) | exige `confirmed=true` |
| `POST /venom/control/pilot` | loop autônomo | dial `autonomy` |

`autonomy`: `observe` (não age), `act_non_sensitive` (padrão — bloqueia
enviar/pagar/excluir), `act_all` (você assume o risco).

Exemplo — preencher um formulário com supervisão:

```bash
curl -s localhost:PORTA/venom/control/pilot -H 'content-type: application/json' \
  -d '{"goal":"preencha o campo Nome com Gabriel e pare antes de enviar","autonomy":"act_non_sensitive"}'
```

## Limites honestos

- **Precisão não é garantida.** "Responder corretamente" depende do raciocínio do
  Nemotron e da qualidade do OCR; valide antes de confiar em algo irreversível.
- **X11 apenas.** Em Wayland o controle não atua (captura de tela pode funcionar).
- **OCR** falha com fontes pequenas/baixo contraste; prefira `point x,y` quando o
  modelo tiver visão de coordenadas.
- Use só em tarefas e alvos seus. Tudo fica no log `venom_pilot_audit.jsonl`.

## Verificado aqui vs. no seu Kali

- ✅ Lógica (gramática, risco), loop com atuador fake, detecção de capacidades,
  rotas e CLI `--check` — testados neste ambiente (sem display).
- 🟡 Cliques/digitação reais, OCR e Nemotron ao vivo — só dá para validar no seu
  Kali com sessão gráfica. É o passo que fica para você à noite.
