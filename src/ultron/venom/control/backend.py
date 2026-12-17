"""Low-level Linux screen capture + input for VENOM, with graceful fallbacks.

Nothing here is imported at module load that needs a display. Every backend is
probed lazily; when none is available the call raises :class:`ControlUnavailable`
with a pt-BR hint on what to install, instead of crashing the server.

Backends, tried in order:
- screen capture:  mss → Pillow ImageGrab → scrot → ImageMagick `import`
- input (mouse/kb): pyautogui → xdotool

X11 only: xdotool and pyautogui do not drive Wayland. On a Wayland session,
`capabilities()` reports it and suggests `ydotool` / switching to Xorg.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field


class ControlUnavailable(RuntimeError):
    """Raised when no backend can satisfy a control request."""


def _has_module(name: str) -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def _session_type() -> str:
    if os.environ.get("WAYLAND_DISPLAY") or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "none"


@dataclass
class Capabilities:
    session: str = "none"            # x11 | wayland | none
    screen_backend: str = ""         # mss | pillow | scrot | imagemagick | ""
    input_backend: str = ""          # pyautogui | xdotool | ""
    ocr: bool = False                # pytesseract + tesseract present
    notes: list[str] = field(default_factory=list)

    @property
    def can_see(self) -> bool:
        return bool(self.screen_backend)

    @property
    def can_act(self) -> bool:
        return bool(self.input_backend) and self.session == "x11"


def _detect_screen_backend() -> str:
    if _session_type() == "none":
        return ""
    if _has_module("mss"):
        return "mss"
    if _has_module("PIL"):
        return "pillow"
    if shutil.which("scrot"):
        return "scrot"
    if shutil.which("import"):  # ImageMagick
        return "imagemagick"
    return ""


def _detect_input_backend() -> str:
    if _has_module("pyautogui"):
        return "pyautogui"
    if shutil.which("xdotool"):
        return "xdotool"
    return ""


def capabilities() -> Capabilities:
    """Probe what this machine can do, without acting."""
    session = _session_type()
    cap = Capabilities(
        session=session,
        screen_backend=_detect_screen_backend(),
        input_backend=_detect_input_backend(),
        ocr=_has_module("pytesseract") and bool(shutil.which("tesseract")),
    )
    if session == "none":
        cap.notes.append("Sem sessao grafica (DISPLAY vazio): controle de tela indisponivel aqui.")
    if session == "wayland":
        cap.notes.append(
            "Sessao Wayland: xdotool/pyautogui nao atuam. Use Xorg (X11) ou instale ydotool."
        )
    if not cap.screen_backend:
        cap.notes.append("Para ver a tela: instale 'mss' (pip) ou 'scrot' (apt).")
    if not cap.input_backend:
        cap.notes.append("Para controlar mouse/teclado: instale 'pyautogui' (pip) ou 'xdotool' (apt).")
    if not cap.ocr:
        cap.notes.append("Para ler a tela por texto: instale 'pytesseract' (pip) + 'tesseract-ocr' (apt).")
    return cap


# --------------------------------------------------------------------------
# Screen capture
# --------------------------------------------------------------------------
def grab_screen() -> tuple[bytes, tuple[int, int]]:
    """Capture the primary screen. Returns (png_bytes, (width, height))."""
    backend = _detect_screen_backend()
    if not backend:
        raise ControlUnavailable(
            "Captura de tela indisponivel. Instale 'mss' (pip) ou 'scrot' (apt), "
            "e rode em uma sessao grafica (X11)."
        )

    if backend == "mss":
        import io

        import mss  # type: ignore
        from PIL import Image  # type: ignore

        with mss.mss() as sct:
            mon = sct.monitors[1]
            shot = sct.grab(mon)
            img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue(), (img.width, img.height)

    if backend == "pillow":
        import io

        from PIL import ImageGrab  # type: ignore

        img = ImageGrab.grab()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue(), (img.width, img.height)

    # subprocess backends write a PNG we read back
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
        path = tf.name
    try:
        if backend == "scrot":
            subprocess.run(["scrot", "-o", path], check=True, timeout=15)
        else:  # imagemagick
            subprocess.run(["import", "-window", "root", path], check=True, timeout=15)
        with open(path, "rb") as fh:
            data = fh.read()
        size = _png_size(data)
        return data, size
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def _png_size(data: bytes) -> tuple[int, int]:
    # PNG: width/height are big-endian uint32 at bytes 16..24
    if len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        w = int.from_bytes(data[16:20], "big")
        h = int.from_bytes(data[20:24], "big")
        return w, h
    return (0, 0)


# --------------------------------------------------------------------------
# Input (mouse / keyboard) — X11 only
# --------------------------------------------------------------------------
def _require_input() -> str:
    backend = _detect_input_backend()
    if not backend:
        raise ControlUnavailable(
            "Controle de mouse/teclado indisponivel. Instale 'pyautogui' (pip) ou 'xdotool' (apt)."
        )
    if _session_type() == "wayland":
        raise ControlUnavailable(
            "Sessao Wayland nao aceita xdotool/pyautogui. Troque para Xorg (X11) ou use ydotool."
        )
    if _session_type() == "none":
        raise ControlUnavailable("Sem sessao grafica (DISPLAY vazio).")
    return backend


def _pg():
    import pyautogui  # type: ignore

    pyautogui.FAILSAFE = True   # slamming the pointer to a corner aborts
    pyautogui.PAUSE = 0.05
    return pyautogui


def pointer_position() -> tuple[int, int]:
    backend = _require_input()
    if backend == "pyautogui":
        x, y = _pg().position()
        return int(x), int(y)
    out = subprocess.run(
        ["xdotool", "getmouselocation", "--shell"], capture_output=True, text=True, timeout=5
    ).stdout
    vals = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    return int(vals.get("X", 0)), int(vals.get("Y", 0))


def move(x: int, y: int, duration: float = 0.3) -> None:
    backend = _require_input()
    if backend == "pyautogui":
        _pg().moveTo(x, y, duration=duration)
    else:
        subprocess.run(["xdotool", "mousemove", str(x), str(y)], check=True, timeout=5)


def click(x: int | None = None, y: int | None = None, *, button: str = "left", clicks: int = 1) -> None:
    backend = _require_input()
    if backend == "pyautogui":
        if x is not None and y is not None:
            _pg().click(x=x, y=y, button=button, clicks=clicks, interval=0.08)
        else:
            _pg().click(button=button, clicks=clicks, interval=0.08)
        return
    if x is not None and y is not None:
        subprocess.run(["xdotool", "mousemove", str(x), str(y)], check=True, timeout=5)
    btn = {"left": "1", "middle": "2", "right": "3"}.get(button, "1")
    for _ in range(max(1, clicks)):
        subprocess.run(["xdotool", "click", btn], check=True, timeout=5)


def type_text(text: str) -> None:
    backend = _require_input()
    if backend == "pyautogui":
        _pg().typewrite(text, interval=0.02)
    else:
        subprocess.run(["xdotool", "type", "--delay", "20", "--", text], check=True, timeout=30)


def press(keys: str) -> None:
    """Press a key or chord, e.g. 'enter', 'ctrl+s', 'alt+Tab'."""
    backend = _require_input()
    combo = [k.strip() for k in keys.replace("+", " ").split() if k.strip()]
    if backend == "pyautogui":
        if len(combo) > 1:
            _pg().hotkey(*combo)
        elif combo:
            _pg().press(combo[0])
        return
    xdo = "+".join(combo) if combo else keys
    subprocess.run(["xdotool", "key", xdo], check=True, timeout=5)


def scroll(amount: int) -> None:
    """Positive scrolls up, negative scrolls down."""
    backend = _require_input()
    if backend == "pyautogui":
        _pg().scroll(amount)
        return
    direction = "4" if amount > 0 else "5"  # X11 buttons 4/5 = wheel up/down
    for _ in range(min(abs(amount), 50)):
        subprocess.run(["xdotool", "click", direction], check=True, timeout=5)
