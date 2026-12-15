"""Pip's built-in brain for the desktop app: a local llama.cpp server plus a small model.

Nothing here runs or downloads anything until the person agrees on the first-run screen.
Every download comes from a pinned, named source and is checked against the SHA256
fingerprint that source publishes before it is used.
"""
import asyncio
import hashlib
import json
import re
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import httpx

# ---- pinned sources (change deliberately, never silently) ----
LLAMA_CPP_REPO = "ggml-org/llama.cpp"
LLAMA_CPP_BUILD = "b12887"
ENGINES = {
    "vulkan": f"llama-{LLAMA_CPP_BUILD}-bin-win-vulkan-x64.zip",  # NVIDIA, AMD and Intel GPUs
    "cpu": f"llama-{LLAMA_CPP_BUILD}-bin-win-cpu-x64.zip",        # no GPU needed
}
MODELS = {
    "large": {"label": "Qwen3.5 4B", "repo": "unsloth/Qwen3.5-4B-GGUF", "file": "Qwen3.5-4B-Q4_K_M.gguf",
              "bytes": 2740937888, "for": "gaming GPUs (6 GB+ video memory)"},
    "medium": {"label": "Qwen3.5 2B", "repo": "unsloth/Qwen3.5-2B-GGUF", "file": "Qwen3.5-2B-Q4_K_M.gguf",
               "bytes": 1280835840, "for": "weaker GPUs and laptops (3 GB+ video memory)"},
    "small": {"label": "Qwen3.5 0.8B", "repo": "unsloth/Qwen3.5-0.8B-GGUF", "file": "Qwen3.5-0.8B-Q4_K_M.gguf",
              "bytes": 532517120, "for": "PCs without a graphics card (runs on the processor, slower)"},
}
ENGINE_BYTES = {"vulkan": 40125428, "cpu": 25430120}
NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW: no console pop-ups


def model_url(m):
    return f"https://huggingface.co/{m['repo']}/resolve/main/{m['file']}"


def engine_url(flavor):
    return f"https://github.com/{LLAMA_CPP_REPO}/releases/download/{LLAMA_CPP_BUILD}/{ENGINES[flavor]}"


# ---- hardware detection (Windows; harmless elsewhere) ----
def detect_hardware():
    gpus = []
    if os.name == "nt":
        # Video memory from the display-driver registry keys: accurate past 4 GB, unlike WMI.
        ps = (r"Get-ItemProperty 'HKLM:\SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*' "
              r"-ErrorAction SilentlyContinue | ForEach-Object { '{0}|{1}' -f $_.DriverDesc, $_.'HardwareInformation.qwMemorySize' }")
        try:
            out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                                 timeout=15, creationflags=NO_WINDOW).stdout
            for line in out.splitlines():
                name, _, mem = line.partition("|")
                if name.strip() and not re.search(r"virtual|remote|basic display|basic render|parsec|meta|spacedesk|indirect|dummy", name, re.I):
                    gpus.append({"name": name.strip(), "vram_gb": round(int(mem) / 2**30, 1) if mem.strip().isdigit() else 0})
        except Exception:
            pass
    ram_gb = 0
    try:
        if os.name == "nt":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong),
                            ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
            ms = MS(); ms.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
            ram_gb = round(ms.total / 2**30)
        else:
            ram_gb = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30)
    except Exception:
        pass
    best = max([g["vram_gb"] for g in gpus] or [0])
    if best >= 5.5:
        tier, flavor = "large", "vulkan"
    elif best >= 2.5:
        tier, flavor = "medium", "vulkan"
    else:
        tier, flavor = "small", "cpu"
    return {"gpus": gpus, "ram_gb": ram_gb, "recommended": tier, "engine": flavor, "os": platform.platform()}


# ---- verified, resumable downloads ----
async def published_sha256(client, url):
    """The fingerprint the source itself publishes for this file."""
    if "huggingface.co" in url:
        r = await client.head(url, follow_redirects=False)
        etag = (r.headers.get("x-linked-etag") or "").strip('"')
        if len(etag) == 64:
            return etag.lower()
    elif "github.com" in url:
        name = url.rsplit("/", 1)[1]
        r = await client.get(f"https://api.github.com/repos/{LLAMA_CPP_REPO}/releases/tags/{LLAMA_CPP_BUILD}")
        for a in r.json().get("assets", []):
            if a.get("name") == name and str(a.get("digest", "")).startswith("sha256:"):
                return a["digest"].split(":", 1)[1].lower()
    raise RuntimeError(f"the source didn't publish a fingerprint for {url.rsplit('/', 1)[1]}, so Pip won't use it")


async def download(client, url, dest: Path, progress):
    expected = await published_sha256(client, url)
    part = dest.with_suffix(dest.suffix + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    async with client.stream("GET", url, headers=headers, follow_redirects=True) as r:
        if r.status_code == 200:
            have = 0  # server ignored the resume request; start over
        elif r.status_code != 206:
            r.raise_for_status()
        total = have + int(r.headers.get("content-length", 0))
        with open(part, "ab" if have else "wb") as f:
            async for chunk in r.aiter_bytes(1 << 20):
                f.write(chunk)
                have += len(chunk)
                progress(have, total)
    h = hashlib.sha256()
    with open(part, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    if h.hexdigest() != expected:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"{dest.name} didn't match its published fingerprint, so it was deleted. Try again.")
    part.replace(dest)


class Engine:
    """Owns the first-run setup, downloads, and the llama-server process."""

    def __init__(self, data_dir: Path):
        base = Path(os.getenv("LOCALAPPDATA") or data_dir)
        self.root = base / "PipCottage"
        self.engine_dir = self.root / "engine" / LLAMA_CPP_BUILD
        self.model_dir = self.root / "models"
        self.prefs_path = data_dir / "brain.json"
        self.prefs = self._load_prefs()
        self.hardware = None
        self.status = "idle"   # idle | needs_setup | downloading | starting | ready | instincts | error
        self.progress = {"step": "", "done": 0, "total": 0}
        self.error = ""
        self.base_url = None
        self.model_name = None
        self.proc = None
        self.choosing = False   # the brain chooser was opened from Settings: his current brain keeps running until a new one is picked

    def _load_prefs(self):
        try:
            return json.loads(self.prefs_path.read_text(encoding="utf-8"))
        except Exception:
            return {}

    def save_prefs(self, **kw):
        self.prefs.update(kw)
        self.prefs_path.write_text(json.dumps(self.prefs, indent=1), encoding="utf-8")

    def public(self):
        return {
            "status": self.status, "choosing": self.choosing, "error": self.error, "progress": self.progress, "hardware": self.hardware,
            "choice": self.prefs.get("tier"), "weather": self.prefs.get("weather", False),
            "models": {k: {**v, "url": model_url(v)} for k, v in MODELS.items()},
            "engine": {"build": LLAMA_CPP_BUILD, "repo": LLAMA_CPP_REPO,
                       "urls": {f: engine_url(f) for f in ENGINES}, "bytes": ENGINE_BYTES},
            "folder": str(self.root),
            "cloud": __import__("app.cloud", fromlist=["public"]).public(),
            "cloud_now": {**(self.prefs.get("cloud") or {}), "key_set": bool(self.prefs.get("cloud_key"))},
        }

    # ---- startup ----
    async def boot(self, brain):
        """Decide where Pip's brain comes from, without downloading anything."""
        self.hardware = await asyncio.to_thread(detect_hardware)
        mode = self.prefs.get("brain")
        if mode == "instincts":
            self.status = "instincts"
            return
        if mode == "cloud" and self.prefs.get("cloud_key"):
            from .cloud import PROVIDERS
            c = self.prefs.get("cloud", {})
            p = PROVIDERS.get(c.get("provider"), PROVIDERS["other"])
            brain.use(c.get("base") or p["base"], c.get("model"), source=f"{p['name']} (online, {c.get('model')})",
                      key=self.prefs["cloud_key"], budget=int(c.get("budget") or p["budget"]))
            self.status = "ready"
            return
        if mode == "ollama" or (mode is None and await self._ollama_models()):
            if mode == "ollama" and not await self._ollama_models():
                # He chose Ollama before, it just isn't open yet. Open it rather than
                # blocking the whole game with the brain chooser.
                try:
                    from . import ollama_help
                    if ollama_help.start_app():
                        for _ in range(20):
                            await asyncio.sleep(1)
                            if await self._ollama_models():
                                break
                except Exception:
                    pass
            if await self._ollama_models():
                self.status = "ready"
                self.error = ""
                brain.use("http://localhost:11434/v1", "auto", source="Ollama on this PC")
                if mode is None:
                    self.save_prefs(brain="ollama")
                return
            if mode == "ollama":
                # Still not there: let him live on instincts and connect the moment Ollama opens.
                self.status = "instincts"
                self.error = "Ollama isn't open, so Pip is running on instincts. Open Ollama and he'll wake up by himself."
                asyncio.create_task(self._wait_for_ollama(brain))
                return
        if mode == "builtin" and self._installed(self.prefs.get("tier")):
            await self.start_server(brain)
            return
        self.status = "needs_setup"

    async def _wait_for_ollama(self, brain):
        while self.prefs.get("brain") == "ollama" and self.status == "instincts":
            await asyncio.sleep(30)
            if self.prefs.get("brain") == "ollama" and self.status == "instincts" and await self._ollama_models():
                self.status = "ready"
                self.error = ""
                brain.use("http://localhost:11434/v1", "auto", source="Ollama on this PC")
                return

    async def _ollama_models(self):
        try:
            async with httpx.AsyncClient(timeout=2) as c:
                return [m["name"] for m in (await c.get("http://localhost:11434/api/tags")).json().get("models", [])]
        except Exception:
            return []

    def _installed(self, tier):
        return bool(tier) and (self.model_dir / MODELS[tier]["file"]).exists() and self._server_exe(self.prefs.get("engine", "vulkan"))

    def _server_exe(self, flavor):
        name = "llama-server.exe" if os.name == "nt" else "llama-server"
        d = self.engine_dir / flavor
        hits = list(d.rglob(name)) if d.exists() else []
        return hits[0] if hits else None

    # ---- consented setup ----
    async def setup(self, brain, tier, engine_flavor):
        self.error = ""
        self.save_prefs(brain="builtin", tier=tier, engine=engine_flavor)
        try:
            self.status = "downloading"
            async with httpx.AsyncClient(timeout=httpx.Timeout(60, read=120)) as c:
                if not self._server_exe(engine_flavor):
                    zpath = self.root / ENGINES[engine_flavor]
                    zpath.parent.mkdir(parents=True, exist_ok=True)
                    await download(c, engine_url(engine_flavor), zpath, self._prog("Downloading the brain engine (llama.cpp)"))
                    with zipfile.ZipFile(zpath) as z:
                        z.extractall(self.engine_dir / engine_flavor)
                    zpath.unlink(missing_ok=True)
                m = MODELS[tier]
                dest = self.model_dir / m["file"]
                if not dest.exists():
                    self.model_dir.mkdir(parents=True, exist_ok=True)
                    await download(c, model_url(m), dest, self._prog(f"Downloading Pip's brain ({m['label']})"))
            await self.start_server(brain)
        except Exception as e:
            self.status, self.error = "error", str(e)[:300]

    def _prog(self, step):
        def f(done, total):
            self.progress = {"step": step, "done": done, "total": total}
        return f

    async def start_server(self, brain):
        tier, flavor = self.prefs["tier"], self.prefs.get("engine", "vulkan")
        exe = self._server_exe(flavor)
        model = self.model_dir / MODELS[tier]["file"]
        self.status, self.progress = "starting", {"step": "Waking Pip up", "done": 0, "total": 0}
        port = _free_port()
        args = [str(exe), "-m", str(model), "--host", "127.0.0.1", "--port", str(port), "-c", "8192",
                "--jinja", "--reasoning-budget", "0", "-ngl", "99" if flavor == "vulkan" else "0"]
        log = open(self.root / "engine.log", "a", encoding="utf-8")
        self.proc = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
                                     cwd=str(exe.parent))
        url = f"http://127.0.0.1:{port}"
        async with httpx.AsyncClient(timeout=2) as c:
            for _ in range(180):  # big models can take a while to load the first time
                if self.proc.poll() is not None:
                    break
                try:
                    if (await c.get(url + "/health")).status_code == 200:
                        self.status = "ready"
                        self.base_url = url + "/v1"
                        brain.use(self.base_url, MODELS[tier]["file"], source=f"{MODELS[tier]['label']}, built in")
                        return
                except Exception:
                    pass
                await asyncio.sleep(1)
        if flavor == "vulkan":  # GPU path failed (old drivers, no Vulkan): fall back to the CPU build, honestly
            self.stop()
            self.error = "Your graphics card couldn't run the engine, so Pip is switching to the processor version."
            await self.setup(brain, tier, "cpu")
            return
        self.stop()
        self.status, self.error = "error", f"The brain engine wouldn't start. Details are in {self.root / 'engine.log'}"

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except Exception:
                self.proc.kill()
        self.proc = None

    def remove(self):
        """Delete the downloaded engine and models (the About tab's 'remove brain' button)."""
        self.stop()
        shutil.rmtree(self.root / "engine", ignore_errors=True)
        shutil.rmtree(self.model_dir, ignore_errors=True)
        self.save_prefs(brain=None, tier=None)
        self.status = "needs_setup"


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p
