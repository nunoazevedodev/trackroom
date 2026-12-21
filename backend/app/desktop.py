"""Track Room as a desktop app: its own window (Edge WebView2 via pywebview),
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

# let the opening screen play its sound signature without a click
os.environ.setdefault("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS", "--autoplay-policy=no-user-gesture-required")
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.environ.get("TRACKROOM_DATA", ROOT / "data"))
LOG_FILE = DATA / "server.log"
ICON = ROOT / "assets" / "trackroom.ico"
PORT = int(os.environ.get("TRACKROOM_PORT", "8765"))
URL = f"http://127.0.0.1:{PORT}"
TITLE = "Track Room"
APP_ID = "TrackRoom.Desktop"

SPLASH_FILE = Path(__file__).with_name("splash.html")
FONT_DIR = ROOT / "frontend" / "dist" / "assets"


def splash_html() -> str:
    """Opening screen, with the app's own Jost embedded (the server that
    serves the font isn't up yet while the splash is showing)."""
    html = SPLASH_FILE.read_text(encoding="utf-8")
    fonts = sorted(FONT_DIR.glob("jost-latin-wght-normal-*.woff2"))
    if fonts:
        import base64

        data = base64.b64encode(fonts[0].read_bytes()).decode("ascii")
        face = ("@font-face { font-family: 'Jost Variable'; font-weight: 100 900; font-display: block; "
                f"src: url(data:font/woff2;base64,{data}) format('woff2'); }}")
        html = html.replace("/*__FONT_FACE__*/", face, 1)
    return html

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
    """False if another Track Room window is already open (then bring it to front)."""
    if not user32:
        return True
    k32 = ctypes.windll.kernel32
    k32.CreateMutexW.restype = ctypes.c_void_p
    # If the lock exists but no Track Room window is showing, the previous app is still
    # shutting down (e.g. reopened right after closing): wait for it instead of quitting.
    deadline = time.monotonic() + 10
    while True:
        handle = k32.CreateMutexW(None, False, "Local\\TrackRoomDesktopApp")
        if k32.GetLastError() != 183:  # ERROR_ALREADY_EXISTS
            return True  # the handle stays open for the life of this process
        hwnd = own_window(any_instance=True)
        if hwnd:
            user32.ShowWindow(ctypes.c_void_p(hwnd), 9)  # SW_RESTORE
            user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
            return False
        k32.CloseHandle(ctypes.c_void_p(handle))
        if time.monotonic() > deadline:
            return False
        time.sleep(0.3)


def own_window(any_instance: bool = False) -> int | None:
    """Visible Track Room app window: of this process, or (any_instance) the app
    window of another Track Room process. Title alone is not enough: a terminal
    can be titled Track Room too, so the window class must be the app's (WinForms)."""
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
    """Window/taskbar icon = the Track Room logo instead of Python's."""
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
    apply_icon(hwnd)


_icons: dict[int, int] = {}


def apply_icon(hwnd) -> None:
    """Set the logo as the window's icons AND its window-class icons. The class icon is what
    Windows falls back to (taskbar, Alt+Tab) whenever the window is restyled, e.g. when it
    switches to full screen, so without it the generic icon came back now and then."""
    load = user32.LoadImageW
    load.restype = ctypes.c_void_p
    set_class = getattr(user32, "SetClassLongPtrW", None) or user32.SetClassLongW
    set_class.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    for size, which, cls in ((32, 0, -34), (256, 1, -14)):  # ICON_SMALL/GCLP_HICONSM, ICON_BIG/GCLP_HICON
        h = _icons.get(size) or load(None, str(ICON), 1, size, size, 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if h:
            _icons[size] = h
            user32.SendMessageW(hwnd, 0x80, which, ctypes.c_void_p(h))  # WM_SETICON
            set_class(hwnd, cls, ctypes.c_void_p(h))


def keep_icon() -> None:
    """Re-apply the icon a few times after start and after full-screen switches."""
    hwnd = own_window()
    if hwnd and ICON.exists():
        apply_icon(hwnd)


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

    class Api:
        """Exposed to the page as window.pywebview.api (F11 toggles full screen)."""

        def toggle_fullscreen(self) -> None:
            window.toggle_fullscreen()
            for delay in (0.1, 0.5):
                threading.Timer(delay, keep_icon).start()

    # Opens in full screen (no title bar/taskbar); F11 switches to a normal window and back.
    window = webview.create_window(
        TITLE, html=splash_html(), width=1440, height=900, min_size=(1000, 620), maximized=True,
        fullscreen=True, background_color="#0a0a0a", text_select=True, js_api=Api(),
    )

    def js(code: str):
        try:
            return window.evaluate_js(code)
        except Exception:  # page not ready / window closing
            return None

    def boot() -> None:
        set_window_icon()
        for delay in (1, 3, 8):  # WebView2/WinForms can reset it while the page loads
            threading.Timer(delay, keep_icon).start()
        # Wait for the real startup (PyTorch/GPU detection can take a while on a busy PC):
        # the splash idles meanwhile. No artificial delay once the server answers.
        started = time.monotonic()
        hinted = False
        while time.monotonic() - started < 300:
            if healthy():
                # Let the splash reach the end of its rest, then open the app: its first frame is the
                # same particle scene, resumed at the same moment (frontend/src/intro.ts).
                js("window.TR && TR.ready()")
                until = time.monotonic() + 12
                while time.monotonic() < until and not js("!!(window.TR && TR.done)"):
                    time.sleep(0.03)
                t = js("window.TR ? TR.t() : 7") or 7
                window.load_url(f"{URL}/?intro={float(t):.2f}")
                return
            if server is not None and (server.error or not server.is_alive()):
                break
            if not hinted and time.monotonic() - started > 6:
                hinted = True
                js("window.TR && TR.status('Carregando o motor de IA')")
            time.sleep(0.25)
        tail = ""
        try:
            tail = "\n".join(LOG_FILE.read_text(encoding="utf-8", errors="replace").splitlines()[-12:])
        except OSError:
            pass
        message_box(f"O Track Room não conseguiu iniciar.\n\nRegistro: {LOG_FILE}\n\n{tail}")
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
        message_box(f"O Track Room não conseguiu abrir:\n\n{exc}\n\nRegistro: {LOG_FILE}")
