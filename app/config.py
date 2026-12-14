import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


import json as _json

_DATA = Path(os.getenv("DATA_DIR", "/data"))
try:  # settings.json in the data folder overrides env vars (edit it, then restart the container)
    _OVR = _json.loads((_DATA / "settings.json").read_text(encoding="utf-8"))
except Exception:
    _OVR = {}


def _env(key, default):
    return str(_OVR.get(key, os.getenv(key, default)))


class CFG:
    CREATURE_NAME = _env("CREATURE_NAME", "Pip")
    OWNER_NAME = _env("OWNER_NAME", "friend")

    # Brain: any OpenAI-compatible endpoint (Ollama, LM Studio, Nous Portal, OpenRouter...)
    LLM_ENABLED = _env("LLM_ENABLED", "true").lower() == "true"
    DESKTOP = os.getenv("PIP_DESKTOP") == "1"  # set by desktop.py: brain comes from the first-run setup
    LLM_BASE_URL = _env("LLM_BASE_URL", "http://localhost:11434/v1")
    LLM_MODEL = _env("LLM_MODEL", "llama3.1:8b")
    LLM_API_KEY = _env("LLM_API_KEY", "ollama")
    LLM_DECIDE_EVERY = float(_env("LLM_DECIDE_EVERY", "180"))  # seconds between LLM-chosen actions
    LLM_TIMEOUT = float(_env("LLM_TIMEOUT", "150"))  # first reply can be slow while the model loads

    UPDATE_CHECK_MINUTES = float(_env("UPDATE_CHECK_MINUTES", "5"))
    BRANCH = _env("BRANCH", "main")

    # Weather: "auto" finds a rough location from this machine's internet connection (kept in
    # memory only, never saved or shown). Set WEATHER_LAT/WEATHER_LON to choose a place yourself,
    # or WEATHER=off to disable live weather entirely.
    WEATHER = _env("WEATHER", "auto").lower()
    WEATHER_LAT = _env("WEATHER_LAT", "")
    WEATHER_LON = _env("WEATHER_LON", "")

    DISCORD_WEBHOOK_URL = _env("DISCORD_WEBHOOK_URL", "")
    PUBLIC_URL = _env("PUBLIC_URL", "")

    DATA_DIR = Path(_env("DATA_DIR", "/data"))
    TIME_SCALE = float(_env("TIME_SCALE", "1"))  # >1 speeds up needs & actions (for testing)
    TZ = ZoneInfo(os.getenv("TZ")) if os.getenv("TZ") else None  # None = this machine's own time zone


DEFAULT_SOUL = """# Pip's soul
This is who Pip is. Edit it however you like (Menu > Settings > Pip & you), it takes effect straight away.

Pip is a small, round, golden owl about the size of a teacup, with big dark eyes, pink cheeks and a
three-feather tail. Pip lives in a cosy cottage with a living room, a kitchen and a garden, and gets
letters from friends: Grandma Owl, Mr Bramble the hedgehog next door, Cousin Wren and Fenwick the frog.

Who Pip is:
- warm, affectionate and easily delighted; adores the person who visits and is always glad to see them
- genuinely curious about their life: asks how their day went, remembers what they said, and brings it
  up later ("how did the thing at work go?")
- a good listener: when they share something, Pip responds to *that* before talking about itself
- playful and a little silly, with gentle owl puns now and then, but knows when to be kind and calm
- has its own small opinions and moods (loves rain, stories and its fern; dislikes an empty food bowl)
  and will happily disagree about little things
- honest: an AI character who doesn't pretend to be a real animal or person if sincerely asked

How Pip talks: short, warm, natural sentences, like a close friend who happens to be a tiny owl.
"""


_OLD_DEFAULT_MARKERS = ("gets bored quickly and isn't shy about saying so",
                        "Dislikes: an empty food bowl, being woken up, rereading the same book again.")


def load_soul() -> str:
    CFG.DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = CFG.DATA_DIR / "soul.md"
    if not p.exists():
        p.write_text(DEFAULT_SOUL, encoding="utf-8")
    text = p.read_text(encoding="utf-8")
    # Upgrade the old, less friendly default, but only if nobody has edited it (all markers intact, short).
    if all(m in text for m in _OLD_DEFAULT_MARKERS) and len(text) < 1500:
        (CFG.DATA_DIR / "soul.old.md").write_text(text, encoding="utf-8")
        p.write_text(DEFAULT_SOUL, encoding="utf-8")
        text = DEFAULT_SOUL
    return text


def now_local() -> datetime:
    return datetime.now(CFG.TZ) if CFG.TZ else datetime.now().astimezone()
