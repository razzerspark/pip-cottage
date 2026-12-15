"""Desktop launcher: runs Pip's cottage locally and shows it in its own window.

Used for the Windows .exe build. Each person gets their own Pip, stored in
%APPDATA%\\PipCottage (soul.md, prefs.json, brain.json and world.json live there).
Flags: --background (start hidden in the tray, used by "start with Windows"),
       --wait-pid N (after an update: wait for the old version to finish saving first).
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path


def data_dir():
    base = os.getenv("APPDATA") or str(Path.home() / ".local" / "share")
    d = Path(base) / "PipCottage"
    d.mkdir(parents=True, exist_ok=True)
    return d


DATA = data_dir()
# Pip's timeline page is written next to the .exe, so it's easy to find and open
os.environ.setdefault("PIP_EXPORT_DIR", str(Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent))
# A windowed .exe has no console: send prints and logs to a file instead of crashing.
if sys.stdout is None or sys.stderr is None:
    sys.stdout = sys.stderr = open(DATA / "pip.log", "a", buffering=1, encoding="utf-8")


def wait_for_old_version():
    if "--wait-pid" not in sys.argv:
        return
    pid = int(sys.argv[sys.argv.index("--wait-pid") + 1])
    if os.name == "nt":
        import ctypes
        h = ctypes.windll.kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
        if h:
            ctypes.windll.kernel32.WaitForSingleObject(h, 30000)
            ctypes.windll.kernel32.CloseHandle(h)


wait_for_old_version()
os.environ.setdefault("DATA_DIR", str(DATA))
os.environ["PIP_DESKTOP"] = "1"
os.environ.setdefault("UPDATE_CHECK_MINUTES", "0")  # the exe updates via the in-app updater, not git
try:
    os.environ.setdefault("OWNER_NAME", os.getlogin())
except Exception:
    pass

import uvicorn  # noqa: E402  (env must be set before the app is imported)

from app.main import app, update_state, world  # noqa: E402


def prefs():
    try:
        return json.loads((DATA / "prefs.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Desktop:
    """Functions the page can call through window.pywebview.api."""

    def __init__(self):
        self._window = None
        self._fs = False
        self._quitting = False
        self._tray = None

    def set_fullscreen(self, on):
        if self._window and bool(on) != self._fs:
            self._window.toggle_fullscreen()
            self._fs = bool(on)

    def open_timeline(self):
        """Open Pip's timeline page (the file next to the .exe) in the normal web browser."""
        page = Path(os.environ.get("PIP_EXPORT_DIR", str(DATA))) / "Pips Timeline.html"
        if page.exists():
            webbrowser.open(page.as_uri())
            return True
        return False

    def open_url(self, url):
        """Pip's websites and sources open in the normal web browser."""
        if url.startswith(("http://127.0.0.1", "https://")):
            webbrowser.open(url)
            return True
        return False

    def open_data_folder(self, sub=""):
        """Show Pip's data folder (in AppData), or Pip's Things / Show Pip inside it, in Explorer."""
        target = DATA / sub if sub in ("Pip's Things", "Show Pip") else DATA
        target.mkdir(parents=True, exist_ok=True)
        try:
            if os.name == "nt":
                os.startfile(str(target))
            else:
                subprocess.Popen(["xdg-open", str(target)])
            return True
        except Exception:
            return False

    def set_size(self, w, h):
        if self._window:
            self._window.resize(int(w), int(h))

    def quit(self):
        self._quitting = True
        if self._tray:
            self._tray.stop()
        if self._window:
            self._window.destroy()

    def restart(self):
        """After an update has been swapped in: start the new version, which waits for this one to exit."""
        path = update_state.get("ready")
        if path:
            subprocess.Popen([path, "--wait-pid", str(os.getpid())], close_fds=True,
                             creationflags=0x00000008 if os.name == "nt" else 0)  # DETACHED_PROCESS
        self.quit()

    # --- tray ---
    def start_tray(self):
        try:
            import pystray
            from PIL import Image, ImageDraw
        except Exception as e:
            print("tray unavailable:", e)
            return
        try:  # the app icon (Pip on his blue badge)
            img = Image.open(Path(getattr(sys, "_MEIPASS", Path(__file__).parent)) / "app" / "static" / "art" / "app_icon.png").resize((64, 64))
        except Exception:
            img = None
        if img is None:
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.ellipse((6, 8, 58, 60), fill=(249, 189, 67))         # Pip's golden body
            d.ellipse((14, 20, 30, 36), fill=(255, 227, 154)); d.ellipse((34, 20, 50, 36), fill=(255, 227, 154))
            d.ellipse((18, 24, 26, 32), fill=(56, 37, 31)); d.ellipse((38, 24, 46, 32), fill=(56, 37, 31))
            d.polygon([(29, 36), (35, 36), (32, 42)], fill=(232, 138, 36))
        self._tray = pystray.Icon("PipCottage", img, "Pip's cottage", menu=pystray.Menu(
            pystray.MenuItem("Open Pip's cottage", lambda: self._window.show(), default=True),
            pystray.MenuItem("Quit (Pip will save)", lambda: self.quit())))
        self._tray.run_detached()

    def on_closing(self):
        """With 'keep Pip living in the tray' on, closing the window only hides it."""
        if prefs().get("tray") and not self._quitting and self._tray:
            self._window.hide()
            return False
        return True


def close_early_splash(*_):
    """The exe shows a small splash while Windows unpacks it; close it once Pip's window is up."""
    try:
        import pyi_splash  # only exists inside the packaged exe
        pyi_splash.close()
    except Exception:
        pass


def main():
    if "--background" in sys.argv:
        close_early_splash()
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, log_level="warning"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(150):
        if server.started:
            break
        time.sleep(0.1)
    url = f"http://127.0.0.1:{port}/"
    print("Pip's cottage running at", url, flush=True)
    p = prefs()
    background = "--background" in sys.argv
    try:
        import webview
        w, h = (int(x) for x in str(p.get("window", "1180x760")).split("x"))
        ui = Desktop()
        ui._window = webview.create_window("Pip's cottage", url, width=w, height=h, min_size=(800, 560),
                                          fullscreen=bool(p.get("fullscreen")), hidden=background,
                                          js_api=ui)
        ui._fs = bool(p.get("fullscreen"))
        ui._window.events.closing += ui.on_closing
        ui._window.events.loaded += close_early_splash
        if p.get("tray") or background:
            ui.start_tray()
        webview.start()
    except Exception as e:
        print("couldn't open a window, using the browser instead:", e)
        close_early_splash()
        webbrowser.open(url)
        try:
            while t.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    server.should_exit = True  # triggers a final save of Pip's world
    t.join(timeout=10)
    finish_wipe()


def finish_wipe():
    """'Delete everything' in Settings: once the app has closed, remove Pip's folders completely."""
    from app.main import WIPE
    if not WIPE:
        return
    import shutil
    try:   # the log file lives in the data folder: let go of it first
        if sys.stdout and getattr(sys.stdout, "name", "").endswith("pip.log"):
            sys.stdout.close()
            sys.stdout = sys.stderr = open(os.devnull, "w")
    except Exception:
        pass
    for link in WIPE.get("shortcuts", []):   # the Downloads shortcuts: remove the link only, never what it points to
        try:
            lp = Path(link)
            if lp.is_symlink():
                lp.unlink()
            elif getattr(lp, "is_junction", lambda: False)():
                os.rmdir(lp)
        except OSError:
            pass
    targets = [WIPE.get("data"), WIPE.get("brain")]
    exp = WIPE.get("export")
    if exp:
        targets += [str(Path(exp) / "Pips Timeline.html"), str(Path(exp) / "Pips Timeline files")]
    for target in filter(None, targets):
        p = Path(target)
        for _ in range(10):   # Windows can hold files for a moment after the window closes
            try:
                if p.is_dir():
                    shutil.rmtree(p)
                elif p.exists():
                    p.unlink()
                break
            except OSError:
                time.sleep(0.5)


if __name__ == "__main__":
    main()
