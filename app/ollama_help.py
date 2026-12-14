"""Helping people use Ollama with Pip: is it installed, is it running, which model to get, and fetching it.

Nothing is downloaded unless the person clicks the button that asks for it.
"""
import asyncio
import json
import os
import subprocess
from pathlib import Path

import httpx

OLLAMA = "http://localhost:11434"
DOWNLOAD_PAGE = "https://ollama.com/download"
# what to suggest for Pip, by video memory (approximate download sizes)
SUGGEST = [(7.0, "qwen3:8b", "about 5.2 GB"), (3.5, "qwen3:4b", "about 2.6 GB"), (0, "qwen3:1.7b", "about 1.4 GB")]

pull_state = {"model": "", "status": "", "done": 0, "total": 0, "error": ""}


def app_path():
    """Where Ollama's desktop app is installed on Windows, if it is."""
    if os.name != "nt":
        return None
    p = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama app.exe"
    return p if p.exists() else None


async def models():
    """Installed models, or None if Ollama isn't running."""
    try:
        async with httpx.AsyncClient(timeout=2) as c:
            return [m["name"] for m in (await c.get(f"{OLLAMA}/api/tags")).json().get("models", [])]
    except Exception:
        return None


def suggest(hardware):
    vram = max([g.get("vram_gb") or 0 for g in (hardware or {}).get("gpus", [])] or [0])
    for need, model, size in SUGGEST:
        if vram >= need:
            return {"model": model, "size": size}


async def status(hardware):
    m = await models()
    return {"running": m is not None, "installed": m is not None or bool(app_path()), "models": m or [],
            "suggest": suggest(hardware), "download_page": DOWNLOAD_PAGE, "pull": pull_state}


def start_app():
    p = app_path()
    if not p:
        return False
    subprocess.Popen([str(p)], cwd=str(p.parent), creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    return True


async def pull(model, on_done=None):
    """Ask Ollama to download a model, keeping progress for the page to show."""
    pull_state.update(model=model, status="starting", done=0, total=0, error="")
    try:
        async with httpx.AsyncClient(timeout=None) as c:
            async with c.stream("POST", f"{OLLAMA}/api/pull", json={"model": model, "stream": True}) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line.strip():
                        continue
                    ev = json.loads(line)
                    if ev.get("error"):
                        raise RuntimeError(ev["error"])
                    pull_state["status"] = ev.get("status", "")
                    if ev.get("total"):
                        pull_state["total"], pull_state["done"] = ev["total"], ev.get("completed", 0)
        pull_state["status"] = "done"
        if on_done:
            await on_done()
    except Exception as e:
        pull_state.update(status="error", error=str(e)[:200] or type(e).__name__)


def start_pull(model, on_done=None):
    if pull_state["status"] not in ("", "done", "error"):
        return False
    asyncio.create_task(pull(model, on_done))
    return True
