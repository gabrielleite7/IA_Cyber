# Instalação do VENOM AI — Windows Edition

## Requisitos

- Windows 11 64-bit (ou Windows 10 22H2 64-bit).
- Microsoft Edge WebView2 Runtime — instalado automaticamente pelo setup.
- Conexão com a internet (apenas para falar com a API do NVIDIA Nemotron).
- Chave da NVIDIA Nemotron (criada em <https://build.nvidia.com/>).

Hardware mínimo recomendado: 8 GB de RAM, 2 GB livres em disco. Opcional:
GPU NVIDIA para aceleração de modelos locais de voz (download sob demanda).

## Passos

1. Baixe `VENOM-AI-Setup.exe` da aba *Actions → venom-windows-build* ou da
   página de releases.
2. Execute o instalador. Aceite o controle de conta de usuário quando
   solicitado.
3. Escolha o diretório de instalação. Marque *Iniciar o VENOM ao concluir*.
4. Na primeira execução:
   - uma esfera flutuante preta (o *orb*) aparece no canto inferior direito;
   - clique para abrir a *Symbiotic Island*;
   - aba **Configurações** → cole a chave da NVIDIA Nemotron → *Salvar*.
     A chave é armazenada no Windows Credential Manager (DPAPI). Nunca em
     arquivos JSON.
5. Opcional: habilite a voz na aba **Voz** → autorize o download dos modelos
   `faster-whisper`, `Piper`, `Silero VAD` e `openWakeWord` (~500 MB).

## Diretórios criados

```
%LOCALAPPDATA%\VENOM-AI\
├── config.json             # preferências (sem segredos)
├── memory\venom.db         # memória local SQLite
├── logs\audit.jsonl        # log do broker
├── projects\               # sandbox do VENOM CODE
├── skills\                 # skills procedimentais exportadas
└── cache\                  # modelos de voz baixados sob demanda
```

## Desinstalar

Painel de Controle → *Aplicativos* → *VENOM AI* → *Desinstalar*. O
desinstalador NSIS remove os binários e atalhos, **preserva** seus dados
em `%LOCALAPPDATA%\VENOM-AI\` por padrão, e oferece a opção de limpá-los
na saída.

## Atualizações

Verifique a aba *Evolution Center → System Health* pelo botão *Checar
atualização*. O instalador substitui binários, preserva memória e
configurações.

## Problemas comuns

| sintoma                                      | diagnóstico                                       |
| -------------------------------------------- | ------------------------------------------------- |
| Orb não aparece                              | WebView2 não instalado — execute o instalador novamente |
| `Conectando…` persistente na Island          | Backend não subiu — veja `logs\audit.jsonl` e Serviços |
| Voz não transcreve                           | Modelo não baixado ou microfone sem permissão em Configurações do Windows |
| Automação recusada com `requires_approval`   | Ação sensível — confirme na janela que aparece   |

## Sem Supabase

A aplicação é offline-first. Supabase é opcional e desligado por padrão.
Para ativá-lo, abra `config.json` e troque `"supabase_enabled": true`.
