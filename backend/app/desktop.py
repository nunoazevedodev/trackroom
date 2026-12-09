"""TRACK ROOM as a desktop app: its own window (Edge WebView2 via pywebview),
no browser and no console. The local server runs inside this process and stops
when the window is closed.

Run with:  backend\\.venv\\Scripts\\pythonw.exe -m app.desktop   (from backend\\)
"""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("TRACKROOM_DATA", ROOT / "data"))
LOG_FILE = DATA / "server.log"
ICON = ROOT / "assets" / "trackroom.ico"
PORT = int(os.environ.get("TRACKROOM_PORT", "8765"))
URL = f"http://127.0.0.1:{PORT}"
TITLE = "TRACK ROOM"
APP_ID = "TrackRoom.Desktop"

LOADING_HTML = """<!doctype html><html><body style="margin:0;height:100vh;display:grid;place-items:center;
background:#0a0a0a;color:#a8a8a8;font:14px 'Segoe UI',system-ui,sans-serif">
<div style="text-align:center"><svg width="56" height="56" viewBox="0 0 24 24">
<rect x="0.5" y="0.5" width="23" height="23" rx="6" fill="#141414" stroke="#fff" stroke-opacity=".35"/>
<g fill="#eee"><rect x="4" y="9" width="2" height="6" rx="1"/><rect x="7.5" y="6" width="2" height="12" rx="1"/>
<rect x="11" y="4" width="2" height="16" rx="1"/><rect x="14.5" y="7" width="2" height="10" rx="1"/>
<rect x="18" y="8.5" width="2" height="7" rx="1"/></g></svg>
<div style="margin-top:14px;letter-spacing:.2em;color:#ededed;font-weight:600">TRACK ROOM</div>
<div style="margin-top:8px">Iniciando…</div></div></body></html>"""

user32 = ctypes.windll.user32 if sys.platform == "win32" else None


def message_box(text: str, title: str = TITLE) -> None:
    if user32:
        user32.MessageBoxW(None, text, title, 0x10)  # MB_ICONERROR
    else:
        print(text, file=sys.stderr)


def healthy(timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(f"{URL}/api/system", timeout=timeout) as r:
            return r.status == 200
    except OSError:
        return False


def setup_logging() -> None:
    """pythonw has no console: send prints and logs to data/server.log."""
    DATA.mkdir(parents=True, exist_ok=True)
    stream = open(LOG_FILE, "a", encoding="utf-8", buffering=1)  # noqa: SIM115 (lives for the process)
    stream.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} app iniciado =====\n")
    if sys.stdout is None or sys.executable.lower().endswith("pythonw.exe"):
        sys.stdout = sys.stderr = stream
    logging.basicConfig(level=logging.INFO, stream=stream, force=True,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def single_instance() -> bool:
    """False if another TRACK ROOM window is already open (then bring it to front)."""
    if not user32:
        return True
    ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\TrackRoomDesktopApp")
    if ctypes.windll.kernel32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
        return True
    hwnd = own_window(any_instance=True)
    if hwnd:
        user32.ShowWindow(ctypes.c_void_p(hwnd), 9)  # SW_RESTORE
        user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
    return False


def own_window(any_instance: bool = False) -> int | None:
    """Visible TRACK ROOM app window: of this process, or (any_instance) the app
    window of another TRACK ROOM process. Title alone is not enough: a terminal
    can be titled TRACK ROOM too, so the window class must be the app's (WinForms)."""
    if not user32:
        return None
    pid = os.getpid()
    found: list[int] = []
    proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def check(hwnd, _):
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
        if (any_instance or owner.value == pid) and user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            buf = ctypes.create_unicode_buffer(64)
            user32.GetWindowTextW(ctypes.c_void_p(hwnd), buf, 64)
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(ctypes.c_void_p(hwnd), cls, 128)
            if buf.value == TITLE and cls.value.startswith("WindowsForms"):
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(proc(check), None)
    return found[0] if found else None


def set_window_icon() -> None:
    """Window/taskbar icon = the TRACK ROOM logo instead of Python's."""
    if not user32 or not ICON.exists():
        return
    hwnd = None
    for _ in range(50):
        hwnd = own_window()
        if hwnd:
            break
        time.sleep(0.1)
    if not hwnd:
        return
    load = user32.LoadImageW
    load.restype = ctypes.c_void_p
    for size, which in ((32, 0), (256, 1)):  # ICON_SMALL, ICON_BIG
        h = load(None, str(ICON), 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if h:
            user32.SendMessageW(hwnd, 0x80, which, ctypes.c_void_p(h))  # WM_SETICON


class ServerThread(threading.Thread):
    """Runs uvicorn in this process so closing the window stops the server."""

    def __init__(self) -> None:
        super().__init__(daemon=True, name="trackroom-server")
        import uvicorn

        sys.path.insert(0, str(ROOT / "backend"))
        config = uvicorn.Config("app.main:app", host="127.0.0.1", port=PORT, log_config=None, access_log=False)
        self.server = uvicorn.Server(config)
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            self.server.run()
        except BaseException as exc:  # reported to the user by the window thread
            self.error = exc
            logging.exception("server crashed")

    def stop(self) -> None:
        self.server.should_exit = True


def main() -> None:
    setup_logging()
    log = logging.getLogger("trackroom.desktop")
    if user32:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    if not single_instance():
        return

    import webview

    server: ServerThread | None = None
    if healthy():
        log.info("server already running at %s (started elsewhere): using it", URL)
    else:
        server = ServerThread()
        server.start()

    window = webview.create_window(
        TITLE, html=LOADING_HTML, width=1440, height=900, min_size=(1000, 620),
        background_color="#0a0a0a", text_select=True,
    )

    def boot() -> None:
        set_window_icon()
        # PyTorch/GPU detection can take a while on a busy PC: wait up to 5 minutes.
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            if healthy():
                window.load_url(URL)
                window.maximize()
                return
            if server is not None and (server.error or not server.is_alive()):
                break
            time.sleep(0.5)
        tail = ""
        try:
            tail = "\n".join(LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()[-12:])
        except OSError:
            pass
        message_box(f"O TRACK ROOM não conseguiu iniciar.\n\nRegistro: {LOG_FILE}\n\n{tail}")
        window.destroy()

    def on_closed() -> None:
        if server is not None:
            server.stop()

    window.events.closed += on_closed
    webview.start(
        boot,
        gui="edgechromium",
        private_mode=False,  # keep the app's settings (panel sizes, last song…) between sessions
        storage_path=str(DATA / "webview"),
    )
    if server is not None:
        server.stop()
        server.join(timeout=10)
    log.info("app closed")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # last resort: never fail silently
        logging.exception("desktop app failed")
        message_box(f"O TRACK ROOM não conseguiu abrir:\n\n{exc}\n\nRegistro: {LOG_FILE}")
