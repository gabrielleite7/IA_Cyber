# VENOM AI — Windows Edition — Guia passo a passo (Gabriel)

Este guia assume que você está no seu Windows (não no Kali) e quer instalar e
usar o VENOM AI — Windows Edition. Siga em ordem.

---

## 1. Baixar o instalador do GitHub

O instalador é gerado automaticamente pelo CI a cada push na branch
`claude/venom-windows`. Para pegar o `.exe`:

1. Abra <https://github.com/gabrielleite7/IA_Cyber/actions/workflows/venom-windows-build.yml>.
2. Clique na última execução **verde** da branch `claude/venom-windows`.
3. Role até o final da página → seção **Artifacts** → clique em **`VENOM-AI-Setup`**
   para baixar o `.zip`.
4. No Windows, clique com o botão direito no `.zip` → *Propriedades* →
   **Desbloquear** → OK (evita o aviso do SmartScreen).
5. Extraia. Dentro vai estar `VENOM-AI-Setup.exe`.

> O artifact dura 30 dias. Depois disso, qualquer push novo regera.

## 2. Instalar

1. Dê **duplo clique** em `VENOM-AI-Setup.exe`.
2. O SmartScreen pode avisar *"Windows protegeu seu PC"*. Clique em
   **Mais informações → Executar assim mesmo**. O instalador não está
   assinado digitalmente ainda (assinatura é opcional para o MVP).
3. Aceite o controle de conta de usuário.
4. Siga o assistente: *Avançar → Avançar → Instalar → Concluir*.
5. Marque **Iniciar o VENOM AI**.

A instalação cria:

```
%LOCALAPPDATA%\VENOM-AI\       ← dados do usuário (memória, logs, config)
C:\Program Files\VENOM AI\     ← binários da aplicação
```

## 3. Primeira execução

Você verá uma **esfera flutuante preta** no canto inferior direito da tela.
Essa é a Island do VENOM.

1. Clique no orb. Ele expande em um painel lateral.
2. A aba **Sistema** (ícone na parte de cima) mostra CPU/RAM/disco em tempo real.
3. Na primeira abertura, o backend sobe sozinho em `127.0.0.1:8787` — o indicador
   "Conectando…" na aba *Conversa* some em alguns segundos.

## 4. Configurar a chave da NVIDIA Nemotron

Enquanto não configurar a chave, o VENOM responde em **modo offline didático**
(só ecoa o que você digitou com uma orientação). Para ativar a inteligência real:

1. Acesse <https://build.nvidia.com/> e crie uma chave de API (gratuita até o limite da conta).
2. Abra o **PowerShell** como *seu usuário normal* (não administrador) e rode:

   ```powershell
   $key = Read-Host -AsSecureString "Cole sua chave Nemotron"
   $plain = [System.Net.NetworkCredential]::new('', $key).Password
   Invoke-RestMethod -Uri "http://127.0.0.1:8787/venom/secret" `
     -Method Post `
     -ContentType "application/json" `
     -Body (@{ name = "nemotron_api_key"; value = $plain } | ConvertTo-Json)
   ```

   A chave é gravada no **Windows Credential Manager** (DPAPI). Não fica em
   nenhum arquivo em claro.

3. Reinicie o backend para que ele leia a chave: feche o VENOM pela área de
   notificação (tray) e abra novamente pelo menu Iniciar.

4. Volte para a Island e teste na aba **Conversa**: *"oi venom, você está online?"*.
   Agora a resposta deve vir do roteador Nemotron Ultra/Super.

## 5. Testar o fluxo básico

Com a chave configurada, faça esses testes (5 minutos no total):

| passo | o que fazer                                      | o que esperar                              |
| ----- | ------------------------------------------------ | ------------------------------------------ |
| 5.1   | Aba *Conversa* → `"quais são seus 5 estados emocionais?"` | resposta real do Nemotron, em pt-BR |
| 5.2   | Fechar a Island, abrir de novo                   | o chat anterior continua no histórico      |
| 5.3   | Reiniciar o Windows                              | VENOM volta; histórico persiste            |
| 5.4   | Aba *Sistema*                                    | CPU/RAM/disco preenchidos                  |
| 5.5   | Clicar com o botão direito no tray               | menu *Abrir / Sair*                        |

## 6. Comandos úteis (PowerShell)

### Ver os logs de ação

```powershell
Get-Content "$env:LOCALAPPDATA\VENOM-AI\logs\audit.jsonl" -Wait
```

### Testar manualmente o backend

```powershell
Invoke-RestMethod "http://127.0.0.1:8787/venom/health"

Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8787/venom/chat" `
  -ContentType "application/json" `
  -Body (@{ session_id = "manual"; text = "diga oi em 5 palavras" } | ConvertTo-Json)
```

### Parar o backend

O backend é filho do processo Tauri. Feche o VENOM pelo tray → **Sair**. Ele
encerra junto. Se ficar órfão:

```powershell
Get-Process venom-backend -ErrorAction SilentlyContinue | Stop-Process
```

### Backup da memória

```powershell
Copy-Item "$env:LOCALAPPDATA\VENOM-AI\memory\venom.db" "$HOME\venom-memory-backup.db"
```

### Resetar tudo (apaga memória e configurações)

```powershell
Remove-Item "$env:LOCALAPPDATA\VENOM-AI" -Recurse -Force
```

## 7. Habilitar a voz (opcional, hoje em contrato)

A camada de voz já tem os contratos prontos (STT, TTS, VAD, wake word) e o
adapter em memória usado nos testes. Os modelos reais (`faster-whisper`, `Piper`,
`Silero VAD`, `openWakeWord`) **não** vêm embarcados no `.exe` por política de
tamanho — serão baixados sob demanda na próxima iteração. Por enquanto, use
o modo texto.

## 8. Desinstalar

Painel de Controle → *Aplicativos* → **VENOM AI** → *Desinstalar*. O instalador:

- remove `C:\Program Files\VENOM AI\`;
- remove atalhos do menu Iniciar;
- **preserva** `%LOCALAPPDATA%\VENOM-AI\` (memória + logs + config) por padrão.

Se quiser apagar seus dados também:

```powershell
Remove-Item "$env:LOCALAPPDATA\VENOM-AI" -Recurse -Force
```

## 9. Problemas comuns

| sintoma                              | diagnóstico                                             |
| ------------------------------------ | ------------------------------------------------------- |
| Orb não aparece                      | WebView2 ausente — execute o instalador de novo        |
| "Conectando…" persistente            | Backend não subiu — veja `audit.jsonl` + Visualizador de Eventos |
| Chat responde "VENOM (offline)"      | Chave Nemotron não foi gravada ou backend não reiniciou |
| SmartScreen bloqueia o `.exe`        | *Mais informações → Executar assim mesmo*; vamos assinar depois |
| Ações `requires_approval`            | Esperado — por design pedem sua autorização explícita   |

## 10. O que esta versão **não** tem ainda

Entrega consciente: é uma Edição Windows real, mas inicial. Faltam, nas
próximas iterações:

- Backends reais de voz baixados sob demanda (hoje só contratos + modo texto).
- Painel visual *Evolution Center* completo (hoje é placeholder).
- Automações GUI (WinUI Automation) — o broker aceita a ação, mas o executor
  rico vem depois.
- Assinatura digital do `.exe` (hoje SmartScreen avisa).
- Atualizador in-app (hoje troca-se baixando novo instalador).
- Instalação em um Windows real validada por mim — eu só valido no runner
  `windows-latest` do GitHub Actions e no smoke test `/venom/health`.
