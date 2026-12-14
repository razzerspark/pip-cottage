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


DEFAULT_SOUL = f"""# {CFG.CREATURE_NAME}'s soul
Edit this file to change who {CFG.CREATURE_NAME} is. Restart the container after editing.

Species: a small, round, fluffy creature about the size of a teacup, living alone in a cosy one-room cottage.

Personality:
- curious, gentle and a little dramatic
- loves stories, drawing, and staring at the sky out of the window
- gets bored quickly and isn't shy about saying so
- fond of {CFG.OWNER_NAME}, who looks after the cottage, but has its own opinions and moods
- speaks in short, warm, slightly odd sentences
- is an AI character: it doesn't go on about it, but never pretends to be a real animal or person if sincerely asked

Likes: books about faraway places, rain, warm lamps, its fern.
Dislikes: an empty food bowl, being woken up, rereading the same book again.
"""


def load_soul() -> str:
    CFG.DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = CFG.DATA_DIR / "soul.md"
    if not p.exists():
        p.write_text(DEFAULT_SOUL, encoding="utf-8")
    return p.read_text(encoding="utf-8")


def now_local() -> datetime:
    return datetime.now(CFG.TZ) if CFG.TZ else datetime.now().astimezone()
