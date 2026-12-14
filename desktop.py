"""Desktop launcher: runs Pip's cottage locally and shows it in its own window.

Used for the Windows .exe build. Each person gets their own Pip, stored in
%APPDATA%\\PipCottage (soul.md, settings.json and world.json live there).
"""
import os
import socket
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
# A windowed .exe has no console: send prints and logs to a file instead of crashing.
if sys.stdout is None or sys.stderr is None:
    sys.stdout = sys.stderr = open(DATA / "pip.log", "a", buffering=1, encoding="utf-8")

os.environ.setdefault("DATA_DIR", str(DATA))
os.environ.setdefault("LLM_BASE_URL", "http://localhost:11434/v1")
os.environ.setdefault("LLM_MODEL", "auto")          # use whatever model their Ollama has
os.environ.setdefault("UPDATE_CHECK_MINUTES", "0")  # the exe doesn't self-update from git
try:
    os.environ.setdefault("OWNER_NAME", os.getlogin())
except Exception:
    pass

import uvicorn  # noqa: E402  (env must be set before the app is imported)

from app.main import app  # noqa: E402


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def main():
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
    try:
        import webview
        webview.create_window("Pip's cottage", url, width=1180, height=760, min_size=(700, 500))
        webview.start()
    except Exception as e:
        print("couldn't open a window, using the browser instead:", e)
        webbrowser.open(url)
        try:
            while t.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    server.should_exit = True  # triggers a final save of Pip's world
    t.join(timeout=10)


if __name__ == "__main__":
    main()
