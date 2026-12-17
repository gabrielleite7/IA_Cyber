# Preview da esfera simbionte (dev)

`venom-orb-preview.html` renderiza a esfera VENOM (mesmos shaders de
`src/lib/venomSymbiote.ts`) de forma standalone, para inspecao visual rapida sem
buildar o frontend inteiro.

```bash
cd frontend/dev
npm init -y >/dev/null 2>&1 && npm install three
python3 -m http.server 8777    # abra http://127.0.0.1:8777/venom-orb-preview.html
```

Os estados renderizados (idle/listen/thinking/speak/error) estao em
`assets/venom-orb-states.png`. O componente real para o app esta em
`frontend/src/lib/venomSymbiote.ts` e consome os mesmos parametros de
`frontend/src/lib/orbStates.ts`.
