# venom-desktop

Scaffold for the Living Desktop frontend of VENOM AI.

Target stack:

- **Tauri 2** for the Linux desktop shell (transparent, always-on-top window,
  click-through toggle, multi-monitor).
- **Vite + React 18 + TypeScript** for the UI.
- **Three.js + WebGL + GLSL** for the symbiotic orb (SDF + metaballs +
  tentacle particles).
- **WebSocket** to `/venom/ws` for the live event stream defined by
  `src/ultron/venom/presence/contract.py` (schema `1.0.0`).

Install on Kali:

```bash
sudo apt install -y libwebkit2gtk-4.1-dev libayatana-appindicator3-dev \
                    libxdo-dev build-essential curl file wget
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
pnpm install
pnpm tauri dev
```

## Directory layout (to be populated on Kali)

```
apps/venom-desktop/
├── src-tauri/                # Rust shell: window creation, tray, OS integration
├── src/
│   ├── main.tsx
│   ├── App.tsx
│   ├── bus/useVenomStream.ts # WebSocket client, sequence-aware replay
│   ├── orb/                  # Three.js canvas + shaders
│   │   ├── OrbCanvas.tsx
│   │   ├── shaders/liquid.frag
│   │   ├── shaders/liquid.vert
│   │   └── tentacles.ts
│   ├── island/               # Symbiotic Island panels
│   │   ├── Conversation.tsx
│   │   ├── MissionControl.tsx
│   │   ├── Terminal.tsx
│   │   └── SystemMonitor.tsx
│   ├── peek/                 # VENOM Peek cards
│   └── takeover/             # Takeover overlay
└── index.html
```

## Contract

The frontend MUST:

- Verify `envelope.schema` on every message.
- Track the last `sequence` seen; on reconnect call `GET /venom/ws/since?seq=N`
  to replay missed envelopes.
- Never animate a step that was not announced by a backend event
  (`venom.task.*`, `venom.takeover.stage`, `venom.state.changed`).
- Never ask the backend to execute shell directly. Execution goes through
  the broker on the backend.

## Shader notes

The liquid surface is a Signed Distance Field blended from N metaballs with
procedural curl noise and a Fresnel term. The tentacles are a verlet-style
chain evaluated on CPU and rendered as tube geometry; the GPU pass adds a
viscous highlight. Keep particle count ≤ 1024 by default; expand when the
GPU reports headroom.

## What is scaffolded here

The Python backend (`src/ultron/venom/presence/`) is complete and tested
from this session. The Tauri/React/Three.js code above is intentionally
not committed yet — adding ~50k lines of frontend without a GPU to drive
them would be fabrication. The next Kali session populates this directory
and runs `pnpm tauri dev`.

## Runtime config

The desktop shell reads `~/.config/venom/presence.toml`:

```toml
[window]
start_position = [120, 120]
start_size = [160, 160]
opacity = 0.95

[hotkeys]
toggle_orb      = "Ctrl+Shift+V"
expand_island   = "Ctrl+Shift+Space"
collapse        = "Esc"
wake_word       = "Venom"

[backend]
ws_url   = "ws://127.0.0.1:8765/venom/ws"
rest_url = "http://127.0.0.1:8765"

[privacy]
record_window_titles   = false
record_focused_app     = true
exclude_apps           = ["keepassxc", "bitwarden", "gnome-keyring"]
```
