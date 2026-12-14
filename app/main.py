import asyncio
import os
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .brain import Brain
from .engine import Engine
from .config import CFG
from .world import GRANTABLE, World

CFG.DATA_DIR.mkdir(parents=True, exist_ok=True)
world = World(CFG.DATA_DIR / "world.json")
brain: Brain = None  # created at startup
engine: Engine = None  # desktop app only: built-in brain and first-run setup
STATIC = Path(__file__).parent / "static"


async def discord(text):
    if not CFG.DISCORD_WEBHOOK_URL:
        return
    if CFG.PUBLIC_URL:
        text += f"\n<{CFG.PUBLIC_URL}>"
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            await c.post(CFG.DISCORD_WEBHOOK_URL, json={"content": text[:1900], "username": CFG.CREATURE_NAME})
    except Exception as e:
        print("discord webhook failed:", e)


async def handle_signal(kind, arg):
    if kind == "decide":
        act, thought, idea = await brain.decide(world.context(), world.options())
        if world.c["action"] and world.c["action"]["phase"] == "ponder":
            world.c["action"] = None
            if act:
                world.start(act, thought, idea)
            else:
                world.start(world._rule_pick(), None)
    elif kind == "request":
        k, item, msg = await brain.request(world.context(), arg)
        r = world.add_request(k, item, msg)
        await discord(f"🐾 **{CFG.CREATURE_NAME}** has a request: *\"{r['message']}\"*\n"
                      f"Wants: **{r['item']}** ({r['kind']}). Approve or deny it in the cottage.")
    elif kind == "diary":
        start = time.time() - 18 * 3600
        mems = [m["text"] for m in world.s["memories"] if m["t"] > start][-30:]
        text = await brain.diary(world.context(), mems)
        world.s["diary"].append({"t": time.time(), "date": arg, "text": text})
        await discord(f"📔 **{CFG.CREATURE_NAME}'s diary, {arg}**\n{text}")


WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "foggy", 48: "foggy",
       51: "drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain", 65: "heavy rain",
       71: "light snow", 73: "snow", 75: "heavy snow", 80: "showers", 81: "showers", 82: "heavy showers",
       95: "thunderstorm", 96: "thunderstorm", 99: "thunderstorm"}


_coords = None  # (lat, lon) - in memory only


async def _locate(c):
    """Rough location for weather: explicit settings first, else IP-based lookup. Never stored."""
    global _coords
    if _coords:
        return _coords
    if CFG.WEATHER_LAT and CFG.WEATHER_LON:
        _coords = (float(CFG.WEATHER_LAT), float(CFG.WEATHER_LON))
    else:
        g = (await c.get("https://get.geojs.io/v1/ip/geo.json")).json()
        _coords = (round(float(g["latitude"]), 1), round(float(g["longitude"]), 1))  # ~10 km precision
    return _coords


async def fetch_weather():
    if CFG.WEATHER == "off":
        return
    if engine and not engine.prefs.get("weather"):  # desktop: only after the person opts in
        return
    try:
        async with httpx.AsyncClient(timeout=15) as c:
            lat, lon = await _locate(c)
            url = (f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
                   "&current=temperature_2m,weather_code,is_day,wind_speed_10m")
            cur = (await c.get(url)).json()["current"]
        code = int(cur["weather_code"])
        new = {"code": code, "desc": WMO.get(code, "odd weather"), "temp": round(cur["temperature_2m"]),
               "wind": round(cur["wind_speed_10m"])}
        old = world.weather
        world.weather = new
        if old and old.get("desc") != new["desc"]:
            world.remember(f"the weather outside changed: {old['desc']} -> {new['desc']}")
    except Exception as e:
        print("weather fetch failed:", repr(e))


def code_version():
    stamp = Path(__file__).parent / "_version.txt"  # written by the exe build
    if stamp.exists():
        return stamp.read_text().strip()
    try:
        return subprocess.run(["git", "-C", str(Path(__file__).parent.parent), "log", "-1", "--format=%h %s"],
                              capture_output=True, text=True, timeout=5).stdout.strip() or "local"
    except Exception:
        return "local"


VERSION = code_version()
REPO_DIR = Path(__file__).parent.parent


async def _git(*args):
    proc = await asyncio.create_subprocess_exec("git", "-C", str(REPO_DIR), *args,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    out, _ = await asyncio.wait_for(proc.communicate(), 60)
    return proc.returncode, out.decode().strip()


async def update_loop():
    """Every few minutes, check GitHub for new code. If there is some, save and exit;
    Docker's restart policy brings Pip back up and start.sh pulls the new code."""
    if not (REPO_DIR / ".git").exists() or CFG.UPDATE_CHECK_MINUTES <= 0:
        return
    while True:
        await asyncio.sleep(CFG.UPDATE_CHECK_MINUTES * 60)
        try:
            rc, _ = await _git("fetch", "--depth", "1", "origin", CFG.BRANCH)
            if rc != 0:
                continue
            _, here = await _git("rev-parse", "HEAD")
            _, there = await _git("rev-parse", "FETCH_HEAD")
            if here and there and here != there:
                print(f"[pip] new code on GitHub ({there[:7]}), restarting to update", flush=True)
                world.remember("felt a funny tingle. something about me is changing...")
                world.save()
                os._exit(0)
        except Exception as e:
            print("update check failed:", repr(e))


async def life_loop():
    last_save = time.time()
    last_weather = 0
    last = time.time()
    while True:
        await asyncio.sleep(1)
        now = time.time()
        world.brain_on = CFG.LLM_ENABLED and brain.connected
        try:
            world.tick(now - last)
        except Exception as e:
            print("tick error:", repr(e))
            world.c["action"] = None
        last = now
        if now - last_weather > 15 * 60:
            last_weather = now
            asyncio.create_task(fetch_weather())
        while world.signals:
            asyncio.create_task(handle_signal(*world.signals.pop(0)))
        if now - last_save > 20:
            world.save()
            last_save = now


@asynccontextmanager
async def lifespan(app):
    global brain, engine
    brain = Brain()
    world.load()
    if CFG.DESKTOP:
        brain.connected = False
        engine = Engine(CFG.DATA_DIR)
        asyncio.create_task(engine.boot(brain))
    task = asyncio.create_task(life_loop())
    updater = asyncio.create_task(update_loop())
    yield
    task.cancel()
    updater.cancel()
    if engine:
        engine.stop()
    world.save()


app = FastAPI(lifespan=lifespan, title=f"{CFG.CREATURE_NAME}'s cottage")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class ChatIn(BaseModel):
    text: str


class DecisionIn(BaseModel):
    approve: bool
    note: str = ""


class GiftIn(BaseModel):
    kind: str
    name: str


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/state")
async def state():
    s = world.public()
    s["brain"] = {"enabled": CFG.LLM_ENABLED and brain.connected, "status": brain.status,
                  "error": brain.last_error, "model": brain.model_name, "source": brain.source}
    s["setup"] = engine.public() if engine else None
    s["about"] = {"data_dir": str(CFG.DATA_DIR), "desktop": CFG.DESKTOP,
                  "weather": (engine.prefs.get("weather", False) if engine else CFG.WEATHER != "off")}
    s["version"] = VERSION
    return s


@app.post("/api/chat")
async def chat(body: ChatIn):
    text = body.text.strip()[:500]
    if not text:
        raise HTTPException(400, "empty")
    act = world.c["action"]
    asleep = bool(act and act["type"] == "sleep" and act["phase"] == "do")
    history = list(world.s["chat"])
    world.s["chat"].append({"t": time.time(), "who": "owner", "text": text})
    reply, req = await brain.chat(world.context(), history, text, asleep)
    world.s["chat"].append({"t": time.time(), "who": "creature", "text": reply})
    world.s["chat"] = world.s["chat"][-200:]
    n = world.c["needs"]
    n["social"] = min(100.0, n["social"] + 12)
    if asleep:
        n["energy"] = max(0.0, n["energy"] - 3)
    world.say(reply)
    world.remember(f'{CFG.OWNER_NAME} said "{text[:80]}" and I said "{reply[:80]}"')
    if req and len(world.pending()) < 4:
        world.add_request(req.get("kind", "decoration"), req.get("item"), reply)
    return {"reply": reply}


@app.post("/api/requests/{rid}")
async def decide_request(rid: str, body: DecisionIn):
    r = world.resolve(rid, body.approve, body.note)
    if not r:
        raise HTTPException(404, "no such pending request")
    world.save()
    return r


@app.post("/api/gift")
async def gift(body: GiftIn):
    if body.kind not in GRANTABLE or not body.name.strip():
        raise HTTPException(400, f"kind must be one of {GRANTABLE}")
    world.gift(body.kind, body.name.strip()[:60])
    world.save()
    return {"ok": True}


class SetupIn(BaseModel):
    tier: str = ""           # large | medium | small, or "" for instincts only
    weather: bool = False


@app.post("/api/setup")
async def setup(body: SetupIn):
    """First-run choice. Nothing is downloaded unless the person picked a brain here."""
    if not engine:
        raise HTTPException(400, "setup is only for the desktop app")
    engine.save_prefs(weather=body.weather)
    if body.weather:
        asyncio.create_task(fetch_weather())
    else:
        world.weather = None
    if not body.tier:
        engine.save_prefs(brain="instincts")
        engine.status = "instincts"
        return {"ok": True}
    if body.tier not in ("large", "medium", "small"):
        raise HTTPException(400, "unknown brain size")
    if engine.status in ("downloading", "starting"):
        raise HTTPException(409, "already setting up")
    flavor = "cpu" if body.tier == "small" else "vulkan"
    asyncio.create_task(engine.setup(brain, body.tier, flavor))
    return {"ok": True}


@app.post("/api/setup/reset")
async def setup_reset():
    """About tab: delete the downloaded brain and show the first-run screen again."""
    if not engine:
        raise HTTPException(400, "setup is only for the desktop app")
    brain.connected = False
    engine.remove()
    return {"ok": True}


@app.get("/api/health")
async def health():
    return {"ok": True}
