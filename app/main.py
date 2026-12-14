import asyncio
import random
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
from . import updater, winsys
from .config import CFG
from . import intent, library, lookup as web, ollama_help
from .memory import ChatLog, Notes, Store
from .world import GRANTABLE, World

CFG.DATA_DIR.mkdir(parents=True, exist_ok=True)
store = Store(CFG.DATA_DIR)
world = World(CFG.DATA_DIR / "world.json", store)
chatlog = ChatLog(store)
notes = Notes(store)
_summarizing = False
brain: Brain = None  # created at startup
PREFS_PATH = CFG.DATA_DIR / "prefs.json"
PREF_DEFAULTS = {"creature_name": "", "owner_name": "", "chatterbox": False, "web_lookup": False, "describe_actions": False, "fullscreen": False, "window": "1180x760",
                 "quality": "medium", "update_check": True, "start_with_windows": False, "tray": False,
                 "sound": True, "volume": 60, "mute_background": True}
update_state = {"check": None, "checked_at": 0, "installing": False, "progress": [0, 0], "error": "", "ready": ""}


def load_prefs():
    import json
    try:
        return {**PREF_DEFAULTS, **json.loads(PREFS_PATH.read_text(encoding="utf-8"))}
    except Exception:
        return dict(PREF_DEFAULTS)


def save_prefs(p):
    import json
    PREFS_PATH.write_text(json.dumps(p, indent=1), encoding="utf-8")


def apply_names(p):
    """Names chosen in Settings win over env vars and settings.json."""
    if p.get("creature_name"):
        CFG.CREATURE_NAME = p["creature_name"]
    if p.get("owner_name"):
        CFG.OWNER_NAME = p["owner_name"]
    if world.s:
        world.c["name"] = CFG.CREATURE_NAME


async def check_updates():
    try:
        update_state["check"] = await updater.check(VERSION)
        update_state["error"] = ""
    except Exception as e:
        update_state["error"] = f"Couldn't reach GitHub to check: {type(e).__name__}"
    update_state["checked_at"] = time.time()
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
        options = None
        if arg == "book":  # ask for a real title from Pip's library, not one already on the shelf
            have = [b["title"] for sh in world.objs("bookshelf") for b in sh["meta"].get("books", [])]
            options = library.pick("books", avoid=have, n=3)
        k, item, msg = await brain.request(world.context(), arg, options)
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
        return subprocess.run(["git", "-C", str(Path(__file__).parent.parent), "log", "-1", "--format=%h"],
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
        if world.s["meta"].get("unsummarized", 0) >= 4:
            asyncio.create_task(maybe_remember())
        if now - last_save > 20:
            world.save()
            last_save = now


@asynccontextmanager
async def lifespan(app):
    global brain, engine
    brain = Brain()
    world.load()
    apply_names(load_prefs())
    if CFG.DESKTOP:
        brain.connected = False
        engine = Engine(CFG.DATA_DIR)
        asyncio.create_task(engine.boot(brain))
        updater.cleanup_old()
        if load_prefs()["update_check"]:
            asyncio.create_task(check_updates())
    task = asyncio.create_task(life_loop())
    git_updates = asyncio.create_task(update_loop())
    yield
    task.cancel()
    git_updates.cancel()
    if engine:
        engine.stop()
    world.save()


app = FastAPI(lifespan=lifespan, title=f"{CFG.CREATURE_NAME}'s cottage")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class ChatIn(BaseModel):
    text: str
    view: str | None = None   # the room you're looking at, for "come here"


class CommandIn(BaseModel):
    action: str               # "cook", "watch"... or "visit:garden"
    room: str | None = None


def doing_text(what):
    from .world import ACTIONS, ROOM_NAMES
    a, _, room = what.partition(":")
    if a == "visit":
        return f"go to the {ROOM_NAMES.get(room, room)}"
    return ACTIONS[a]["label"] if a in ACTIONS else a


@app.post("/api/command")
async def command(body: CommandIn):
    """Clicking something in a room, or "Call Pip here": he goes and does it, whatever he was up to."""
    said = world.command(body.action[:30], body.room if body.room in ("living", "kitchen") else None)
    if said is None:
        raise HTTPException(400, "he doesn't know how to do that")
    world.say(said)
    meta = world.s["meta"]
    meta["last_seen"] = time.time()
    world.save()
    return {"said": said}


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
                  "error": brain.last_error, "model": brain.model_name, "source": brain.source,
                  "friendly": friendly(brain.last_error) if brain.status == "error" else ""}
    s["setup"] = engine.public() if engine else None
    s["about"] = {"data_dir": str(CFG.DATA_DIR), "desktop": CFG.DESKTOP,
                  "weather": (engine.prefs.get("weather", False) if engine else CFG.WEATHER != "off")}
    s["version"] = VERSION
    return s


def mood_line(chatty=True):
    c = world.c
    w = world.weather
    act = world.public()["creature"]["label"]
    if not chatty:  # no hints about his own activities, so he talks about what you said
        return f"It's {time.strftime('%A %H:%M')}" + (" at night." if world.is_night() else ".")
    media = [m["text"] for m in world.s["memories"] if m["text"].startswith(("watched ", "listened to ", "read \""))][-4:]
    lately = (" Lately you " + "; ".join(media) + ".") if media else ""
    return (f"you're feeling {world.mood()} and were {act}.{lately} It's {time.strftime('%A %H:%M')}"
            f"{' at night' if world.is_night() else ''}." + (f" Outside it's {w['desc']}, {w['temp']}°C." if w else ""))


def memory_for(text, history, now):
    about, rel = notes.relevant(text)
    summaries = [n for n in notes.items if n["kind"] == "summary"][-3:]
    rel = [n for n in rel if n["kind"] != "summary"][:5]
    # only recall older messages: not the one just sent, nor the ones already in the conversation window
    since = min(history[-16]["t"] if len(history) >= 16 else (history[0]["t"] if history else now), now)
    recalled = chatlog.search(text, exclude_after=since)
    return brain._memory_block(about, rel, recalled, summaries)


@app.post("/api/chat")
async def chat(body: ChatIn):
    text = body.text.strip()[:500]
    if not text:
        raise HTTPException(400, "empty")
    act = world.c["action"]
    asleep = bool(act and act["type"] == "sleep" and act["phase"] == "do")
    world.start_chatting()
    # "go to the garden", "watch some TV": he does it straight away, without waiting on the brain
    asked = intent.parse(text, CFG.CREATURE_NAME, body.view if body.view in ("living", "kitchen", "garden") else None)
    asked_reply = world.command(asked) if asked else None
    doing = doing_text(asked) if asked_reply else None
    history = list(world.s["chat"])
    now = time.time()
    world.s["chat"].append({"t": now, "who": "owner", "text": text})
    chatlog.append("owner", text)
    prefs = load_prefs()
    t_reply = time.time()
    reply, want = await brain.chat(mood_line(prefs["chatterbox"]), memory_for(text, history, now), history, text, asleep,
                                   chatty=prefs["chatterbox"], can_lookup=prefs["web_lookup"],
                                   actions=prefs["describe_actions"], doing=doing)
    # a near-copy of something he just said? ask once more for something fresh
    recent = [m["text"] for m in history if m["who"] == "creature"][-4:]
    def same(a, b):
        wa, wb = set(a.lower().split()), set(b.lower().split())
        return wa and wb and len(wa & wb) / len(wa | wb) > 0.6
    if any(same(reply, r) for r in recent):
        reply, want = await brain.chat(mood_line(prefs["chatterbox"]), memory_for(text, history, now), history,
                                       text + " (say something new, don't repeat yourself)", asleep,
                                       chatty=prefs["chatterbox"], can_lookup=prefs["web_lookup"],
                                       actions=prefs["describe_actions"], doing=doing)
    if brain.connected and brain.status == "ok":
        last_reply.update(secs=round(time.time() - t_reply, 1), t=time.time())
    do = None if asked_reply else getattr(brain, "last_do", None)
    if asked_reply and not brain.connected:
        reply = asked_reply
    msg = {"t": time.time(), "who": "creature", "text": reply}
    if getattr(brain, "last_lookup", None):
        msg["lookup"] = {"id": f"{time.time():.0f}", "query": brain.last_lookup, "status": "asking"}
    world.s["chat"].append(msg)
    world.s["chat"] = world.s["chat"][-200:]
    chatlog.append("creature", reply)
    meta = world.s["meta"]
    meta["unsummarized"] = meta.get("unsummarized", 0) + 2
    meta["last_chat_t"] = time.time()
    meta["last_seen"] = time.time()
    n = world.c["needs"]
    n["social"] = min(100.0, n["social"] + 12)
    if asleep:
        n["energy"] = max(0.0, n["energy"] - 3)
    world.say(reply)
    if do:  # the brain agreed to do something we didn't spot: he really does it
        world.command(f"visit:{do[3:]}" if do.startswith("go_") else do)
    if want and len(world.pending()) < 4:
        r = world.add_request(want.get("kind", "decoration"), want.get("item"), reply)
        await discord(f"🐾 **{CFG.CREATURE_NAME}** has a request: *\"{r['message']}\"*\nWants: **{r['item']}**")
    return {"reply": reply}


async def maybe_remember():
    """When a conversation goes quiet (3 min) or gets long, Pip writes notes about it, then backs up."""
    global _summarizing
    meta = world.s["meta"]
    pending = meta.get("unsummarized", 0)
    quiet = time.time() - meta.get("last_chat_t", 0) > 180
    if _summarizing or not brain.connected or pending < 4 or not (quiet or pending >= 24):
        return
    _summarizing = True
    try:
        since = meta.get("summarized_upto", 0)
        lines = [m for m in chatlog.lines(months=2) if m["t"] > since][-40:]
        if lines:
            facts, summary = await brain.remember_conversation(lines, [n for n in notes.items if n["kind"] == "about_owner"])
            for f in facts:
                notes.add("about_owner", f)
            if summary:
                notes.add("summary", summary)
            notes.save()          # written safely + backed up
            chatlog.backup()      # back up this month's chat log too
            meta["summarized_upto"] = lines[-1]["t"]
            meta["unsummarized"] = 0
            world.remember(f"thought about our chat and wrote down {len(facts)} thing(s) to remember")
            world.save(force_backup=True)
    except Exception as e:
        print("couldn't write notes about the chat:", repr(e))
    finally:
        _summarizing = False


class LookupIn(BaseModel):
    allow: bool


@app.post("/api/lookup/{lid}")
async def answer_lookup(lid: str, body: LookupIn):
    """The person's answer to "can I look that up?". Nothing goes online unless allow is true."""
    msg = next((m for m in reversed(world.s["chat"]) if m.get("lookup", {}).get("id") == lid), None)
    if not msg or msg["lookup"]["status"] != "asking":
        raise HTTPException(404, "no such question")
    if not load_prefs()["web_lookup"]:
        raise HTTPException(403, "looking things up is switched off in Settings")
    q = msg["lookup"]["query"]
    if not body.allow:
        msg["lookup"]["status"] = "declined"
        reply, sources = random.choice(["okay! no peeking.", "alright, we'll leave it a mystery.", "fair enough!"]), []
    else:
        msg["lookup"]["status"] = "searching"
        world.start_chatting()
        world.say(f'looking up "{q}"...')
        findings, sources = await web.search(q)
        try:
            reply = await brain.tell_findings(q, findings, load_prefs()["chatterbox"])
        except Exception:
            reply = "I found some things but my head went fuzzy reading them. the links are below!" if sources \
                else "I couldn't find anything, sorry."
        msg["lookup"]["status"] = "done"
        world.remember(f'looked up "{q}" online for {CFG.OWNER_NAME}')
    out = {"t": time.time(), "who": "creature", "text": reply}
    if sources:
        out["sources"] = sources[:3]
    world.s["chat"].append(out)
    chatlog.append("creature", reply + "".join(f"\n(source: {s['url']})" for s in sources[:3]))
    world.say(reply)
    world.s["meta"]["unsummarized"] = world.s["meta"].get("unsummarized", 0) + 1
    return out


@app.post("/api/hello")
async def hello():
    """The page calls this when it's opened or comes back into view. Pip greets you after a while away."""
    meta = world.s["meta"]
    away = time.time() - meta.get("last_seen", 0)
    meta["last_seen"] = time.time()
    act = world.c["action"]
    asleep = bool(act and act["type"] == "sleep" and act["phase"] == "do")
    if away < 20 * 60 or asleep or not brain.connected or meta.get("last_seen_greet", 0) > time.time() - 600:
        return {"greeted": False}
    meta["last_seen_greet"] = time.time()
    try:
        about, _ = notes.relevant("")
        summaries = [n for n in notes.items if n["kind"] == "summary"][-2:]
        mins = int(away // 60) if away < 10 * 86400 else "a long time"
        text = await brain.greet(mood_line(), brain._memory_block(about, [], [], summaries), mins)
    except Exception:
        return {"greeted": False}
    world.start_chatting()
    world.s["chat"].append({"t": time.time(), "who": "creature", "text": text})
    chatlog.append("creature", text)
    world.say(text)
    return {"greeted": True}


@app.get("/api/notes")
async def get_notes():
    return {"notes": list(reversed(notes.items)), "backups": store.backup_info(),
            "chat_folder": str(chatlog.dir)}


@app.delete("/api/notes/{nid}")
async def delete_note(nid: str):
    notes.delete(nid)
    world.remember("forgot something, on purpose.")
    return {"ok": True}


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


class SettingsIn(BaseModel):
    creature_name: str | None = None
    owner_name: str | None = None
    fullscreen: bool | None = None
    window: str | None = None
    quality: str | None = None
    update_check: bool | None = None
    start_with_windows: bool | None = None
    tray: bool | None = None
    weather: bool | None = None
    chatterbox: bool | None = None
    describe_actions: bool | None = None
    web_lookup: bool | None = None
    sound: bool | None = None
    volume: int | None = None
    mute_background: bool | None = None


@app.get("/api/settings")
async def get_settings():
    p = load_prefs()
    return {**p, "creature_name": CFG.CREATURE_NAME, "owner_name": CFG.OWNER_NAME,
            "soul": brain.soul, "desktop": CFG.DESKTOP, "can_autostart": winsys.can_autostart(),
            "weather": engine.prefs.get("weather", False) if engine else CFG.WEATHER != "off",
            "ollama": bool(engine and await engine._ollama_models()),
            "brain_mode": engine.prefs.get("brain") if engine else "server"}


@app.post("/api/settings")
async def set_settings(body: SettingsIn):
    p = load_prefs()
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    if "creature_name" in changes:
        changes["creature_name"] = changes["creature_name"].strip()[:24] or "Pip"
    if "owner_name" in changes:
        changes["owner_name"] = changes["owner_name"].strip()[:24] or "friend"
    if "volume" in changes:
        changes["volume"] = max(0, min(100, changes["volume"]))
    if changes.get("quality") not in (None, "low", "medium", "high"):
        raise HTTPException(400, "quality must be low, medium or high")
    if "weather" in changes:
        on = changes.pop("weather")
        if engine:
            engine.save_prefs(weather=on)
        if on:
            asyncio.create_task(fetch_weather())
        else:
            world.weather = None
    if "start_with_windows" in changes and not winsys.set_autostart(changes["start_with_windows"]):
        changes["start_with_windows"] = False
    p.update(changes)
    save_prefs(p)
    apply_names(p)
    return await get_settings()


class SoulIn(BaseModel):
    text: str


@app.post("/api/settings/soul")
async def set_soul(body: SoulIn):
    from .config import DEFAULT_SOUL
    text = body.text.strip() or DEFAULT_SOUL
    store.backup(CFG.DATA_DIR / "soul.md") if (CFG.DATA_DIR / "soul.md").exists() else None
    (CFG.DATA_DIR / "soul.md").write_text(text[:8000], encoding="utf-8")
    brain.soul = text[:8000]
    world.remember("felt like a slightly different version of myself today.")
    return {"ok": True, "soul": brain.soul}


@app.post("/api/brain/ollama")
async def use_ollama():
    if not engine or not await engine._ollama_models():
        raise HTTPException(400, "Ollama isn't running on this PC")
    engine.stop()
    engine.save_prefs(brain="ollama")
    await engine.boot(brain)
    return {"ok": True}


last_reply = {"secs": None, "t": 0}


def friendly(err):
    """Turn a technical brain error into something a person can act on."""
    e = (err or "").lower()
    if not e:
        return ""
    if "connect" in e or "refused" in e or "no brain connected" in e:
        return f"{CFG.CREATURE_NAME} can't reach his brain. If you use Ollama, check it's open (look for the llama icon by the clock)."
    if "timeout" in e:
        return (f"{CFG.CREATURE_NAME}'s brain is taking too long to answer. On an older PC, try a smaller brain "
                f"(Settings → Brain & weather → Choose a different brain).")
    if "404" in e or "not found" in e:
        return "The brain model can't be found. Choose a brain again in Settings → Brain & weather."
    if "memory" in e or "oom" in e:
        return "The brain ran out of memory. Try a smaller brain in Settings → Brain & weather."
    return f"Something went wrong with {CFG.CREATURE_NAME}'s brain. Details: {err[:160]}"


@app.get("/api/ollama")
async def ollama_status():
    return await ollama_help.status(engine.hardware if engine else None)


@app.post("/api/ollama/start")
async def ollama_start():
    if not ollama_help.start_app():
        raise HTTPException(404, "Ollama isn't installed on this PC")
    return {"ok": True}


class PullIn(BaseModel):
    model: str


@app.post("/api/ollama/pull")
async def ollama_pull(body: PullIn):
    """Download a model through Ollama. Only the suggested models can be asked for from here."""
    if body.model not in [m for _, m, _ in ollama_help.SUGGEST]:
        raise HTTPException(400, "that model isn't one of the suggestions")
    if await ollama_help.models() is None:
        raise HTTPException(400, "Ollama isn't running")

    async def switch():
        if engine:
            engine.stop()
            engine.save_prefs(brain="ollama")
            await engine.boot(brain)
        brain.use("http://localhost:11434/v1", body.model, source="Ollama on this PC")
        world.remember("felt my thoughts get a little clearer today.")

    if not ollama_help.start_pull(body.model, switch):
        raise HTTPException(409, "already downloading")
    return {"ok": True}


@app.get("/api/check")
async def check_setup():
    """The 'Check my setup' panel: what's working, and a fix for anything that isn't."""
    out = []
    b = brain
    if not (CFG.LLM_ENABLED and b.connected):
        out.append({"ok": "warn", "what": "Brain", "says": f"No brain yet: {CFG.CREATURE_NAME} lives on instincts and can't talk.",
                    "fix": "Choose a brain in Settings → Brain & weather."})
    elif b.status == "error":
        out.append({"ok": "bad", "what": "Brain", "says": friendly(b.last_error), "fix": ""})
    else:
        src = getattr(b, "source", "") or "a brain server"
        model = b.model_name or ""
        speed = last_reply["secs"]
        out.append({"ok": "good", "what": "Brain", "says": f"Working: {src}{' · ' + model if model and model != 'auto' else ''}"
                    + (f". Last reply took {speed} s." if speed is not None else "."),
                    "fix": "Replies over 20 s? A smaller brain will feel snappier." if speed and speed > 20 else ""})
    if engine and engine.prefs.get("brain") == "builtin":
        gpu = engine.prefs.get("engine", "vulkan") == "vulkan"
        out.append({"ok": "good" if gpu else "warn", "what": "Graphics card",
                    "says": "Pip's brain is using your graphics card." if gpu else "Pip's brain is running on the processor, so replies are slower.",
                    "fix": "" if gpu else "That's normal on PCs without a separate graphics card."})
    try:
        t = CFG.DATA_DIR / ".write-test"
        t.write_text("ok", encoding="utf-8")
        t.unlink()
        out.append({"ok": "good", "what": "Saving", "says": f"{CFG.CREATURE_NAME}'s memories save and back up properly.", "fix": ""})
    except Exception as e:
        out.append({"ok": "bad", "what": "Saving", "says": f"Can't save to {CFG.DATA_DIR}.", "fix": f"Check that folder isn't read-only. ({e})"})
    if engine:
        o = await ollama_help.status(engine.hardware)
        if o["running"]:
            out.append({"ok": "good", "what": "Ollama", "says": f"Running, with {len(o['models'])} model(s).", "fix": ""})
        elif o["installed"]:
            out.append({"ok": "warn", "what": "Ollama", "says": "Installed, but not running.", "fix": "Open Ollama from the Start menu (optional)."})
        else:
            out.append({"ok": "info", "what": "Ollama", "says": "Not installed. That's fine; it's optional.", "fix": ""})
    return {"checks": out}


@app.post("/api/brain/change")
async def change_brain():
    """Show the brain chooser again without deleting anything already downloaded."""
    if not engine:
        raise HTTPException(400, "desktop app only")
    engine.stop()
    brain.connected = False
    engine.status = "needs_setup"
    return {"ok": True}


@app.get("/api/update")
async def get_update(check: bool = False):
    if check:
        await check_updates()
    return {**update_state, "auto": load_prefs()["update_check"], "version": VERSION}


@app.post("/api/update/install")
async def install_update():
    if update_state["installing"]:
        raise HTTPException(409, "already updating")

    async def run():
        update_state.update(installing=True, error="", ready="")
        try:
            world.save()
            path = await updater.install(lambda d, t: update_state.__setitem__("progress", [d, t]))
            update_state["ready"] = path
        except Exception as e:
            update_state["error"] = str(e)[:300]
        finally:
            update_state["installing"] = False
    asyncio.create_task(run())
    return {"ok": True}


@app.get("/api/health")
async def health():
    return {"ok": True}
