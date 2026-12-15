import asyncio
import random
import re
import os
import subprocess
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .brain import Brain
from .engine import Engine
from . import updater, winsys
from .config import CFG
from . import intent, library, lookup as web, ollama_help
from .mail import Mailbox, fallback_letter, PLACES
from .timeline import Timeline, fallback_post
from .saves import Saves
from . import personalities, crafts
from .hobbies import Hobbies
from . import hobbies as hobbies_mod
from .lifecal import LifeCalendar
from .showcase import Showcase
from .scrapbook import Scrapbook
from . import music
from .inner import InnerLife, night, WORDS
from .threads import Threads
from .world import ACTIONS
from .memory import ChatLog, Notes, Store
from .people import PeopleBook
from .world import GRANTABLE, World

CFG.DATA_DIR.mkdir(parents=True, exist_ok=True)
store = Store(CFG.DATA_DIR)
world = World(CFG.DATA_DIR / "world.json", store)
mailbox = Mailbox(CFG.DATA_DIR / "mail.json", store)
pending_replies = []   # (due time, letter id): Pip writing back to you
timeline = Timeline(CFG.DATA_DIR / "timeline.json", store, CFG.DATA_DIR / "timeline_photos")
if CFG.DESKTOP and os.environ.get("PIP_EXPORT_DIR"):
    timeline.export_dir = os.environ["PIP_EXPORT_DIR"]


saves = Saves(CFG.DATA_DIR)


def pip_id():
    import uuid as _u
    return world.s["meta"].setdefault("pip_id", _u.uuid4().hex[:12])


def pip_meta():
    days = max(1, int((time.time() - world.s.get("created", time.time())) // 86400) + 1)
    return {"name": CFG.CREATURE_NAME, "started": world.s.get("created"), "days": days,
            "memories": len(world.s["memories"]), "letters": len(mailbox.d["letters"]),
            "posts": len(timeline.d["posts"]), "season": world.season()[0]}


def reload_life():
    """After a new game or a load: every part of Pip's life re-reads its files."""
    world.s = None
    world.load()
    notes.items = store.read_json(notes.path, [])
    fresh_people = PeopleBook(store)
    people.people, people.studied_upto = fresh_people.people, fresh_people.studied_upto
    fresh_mail = Mailbox(CFG.DATA_DIR / "mail.json", store)
    mailbox.d = fresh_mail.d
    hobbies.d = Hobbies(hobbies.path, store, hobbies.sites).d
    calendar.d = LifeCalendar(calendar.path, store).d
    showcase.d = Showcase(CFG.DATA_DIR, store).d
    scrapbook.d = Scrapbook(CFG.DATA_DIR, store).d
    inner.d = InnerLife(inner.path, store).d
    export = timeline.export_dir
    fresh_tl = Timeline(CFG.DATA_DIR / "timeline.json", store, CFG.DATA_DIR / "timeline_photos")
    timeline.d = fresh_tl.d
    timeline.photos.mkdir(parents=True, exist_ok=True)
    timeline.export_dir = export
    chatlog.dir.mkdir(parents=True, exist_ok=True)
    pending_replies.clear()
    from .config import load_soul
    brain.soul = load_soul()
    world.save(force_backup=True)


def timeline_event(what, detail=""):
    timeline.event(what, detail)


BEHIND_THE_SCENES = ("thought about our chat", "wrote down", "looked up", "looking up", "everything went dark", "slightly different",
                     "heard about someone new", "asked ", "the weather outside changed", "woke up because", "muddled feeling")


async def maybe_post(now, force=False, photo=None):
    """Now and then Pip posts about ONE thing he really did since his last post."""
    since = [m for m in world.s["memories"] if m["t"] > timeline.d["last_post"]
             and not any(b in m["text"].lower() for b in BEHIND_THE_SCENES)]
    events = timeline.d["events"]
    if not since and not events and not force:
        timeline.skip(now)
        return
    if random.random() < 0.3 and not events and not force:   # posting should feel natural, not mandatory
        timeline.skip(now)
        return
    season = world.season()[0]
    text = ""
    # pick one moment worth sharing: a letter or a harvest first, otherwise something recent
    topic = (f"{events[-1]['what']}: {events[-1]['detail']}" if events else random.choice(since[-4:])["text"] if since else "")
    if CFG.LLM_ENABLED and brain.connected and topic:
        try:
            text = (await brain._call(
                f"You're feeling {inner.mood_line()}. "
                f"Write a short post for your own little social media page (max 200 characters) about just this one "
                f"thing that happened today: {topic}\nIt's {season}. One or two natural sentences in first person, like a "
                f"real post: how it felt or a funny detail. Don't list other things. At most one emoji, no hashtags, "
                f"don't mention {CFG.OWNER_NAME} by name. Write only the post.",
                json_mode=False, max_tokens=80)).strip().strip('"')
        except Exception:
            text = ""
    text = text or fallback_post([{"text": topic}] if topic else since)
    timeline.name = CFG.CREATURE_NAME
    timeline.add(text, season, world.c.get("room", "living"), want_photo=random.random() < 0.5 if photo is None else photo)
chatlog = ChatLog(store)
hobbies = Hobbies(CFG.DATA_DIR / "hobbies.json", store, CFG.DATA_DIR / "sites")
calendar = LifeCalendar(CFG.DATA_DIR / "calendar.json", store)
showcase = Showcase(CFG.DATA_DIR, store)
scrapbook = Scrapbook(CFG.DATA_DIR, store)
inner = InnerLife(CFG.DATA_DIR / "inner.json", store)
threads = Threads(inner, hobbies)
inner.listeners.append(threads.on_event)
notes = Notes(store)
people = PeopleBook(store)
_summarizing = False
_studying = False
brain: Brain = None  # created at startup
PREFS_PATH = CFG.DATA_DIR / "prefs.json"
PREF_DEFAULTS = {"creature_name": "", "owner_name": "", "chatterbox": False, "web_lookup": False, "describe_actions": False, "fullscreen": False, "window": "1180x760",
                 "quality": "medium", "update_check": True, "start_with_windows": False, "tray": False,
                 "sound": True, "volume": 60, "mute_background": True, "season": "auto",
                 "pip_draws": True, "hobby_web": False, "own_mind": False, "image_engine": "off", "image_url": "", "image_key": "", "image_model": ""}
update_state = {"check": None, "checked_at": 0, "installing": False, "progress": [0, 0], "error": "", "ready": ""}


def load_prefs():
    import json
    try:
        return {**PREF_DEFAULTS, **json.loads(PREFS_PATH.read_text(encoding="utf-8"))}
    except Exception:
        return dict(PREF_DEFAULTS)


def save_prefs(p):
    import json
    if Store.frozen:
        return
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


def pip_news_for_friends():
    """What his friends would have heard about: his big project, his proudest moments, things he's made.
    Anything about you (your chats, photos you showed him, what you said) stays between you and Pip."""
    owner = CFG.OWNER_NAME.lower()
    private = lambda t: owner in t.lower() or any(w in t.lower() for w in ("picture", "photo", "scrapbook", "chat", "showed me"))
    news = []
    cur = hobbies.current()
    if cur:
        h = cur["hours"]
        news.append(f"he's deep into a project learning about {cur['topic']} ({h:g} hour{'' if h == 1 else 's'} so far)")
    week = time.time() - 10 * 86400
    news += [m["text"] for m in sorted(inner.d["milestones"], key=lambda m: -m["t"]) if m["t"] > week and not private(m["text"])][:3]
    tunes = [t["title"] for t in (world.s["meta"].get("tunes") or [])][-1:]
    if tunes:
        news.append(f"he's learning the ukulele and wrote a tune called \"{tunes[0]}\"")
    dull = ("snack", "woke up", "went dark", "washed up", "wander", "looked out of the window", "becoming", "to remember")
    news += [m["text"] for m in world.s["memories"][-12:] if not any(d in m["text"] for d in dull) and not private(m["text"])][-3:]
    out, seen = [], set()
    for n in news:      # no repeats: skip anything mostly about something already said
        words = {w.strip('",.():').lower() for w in n.split() if len(w.strip('",.():')) > 3}
        if words and len(words & seen) / len(words) > 0.34:
            continue
        seen |= words
        out.append(n)
    return "; ".join(out[:6]) or "a quiet time at the cottage"


async def write_letter(c, kind, place=None):
    """A letter from one of Pip's friends, in their own voice; ready-written ones when there's no brain."""
    season = world.season()[0]
    if not (CFG.LLM_ENABLED and brain.connected):
        return fallback_letter(c, season)
    hist = mailbox.history_with(c["id"])
    past = "\n".join(f"- {'you wrote' if l['from'] == c['id'] else 'Pip wrote'}: {l['body'][:220]}" for l in hist) or "- (this is your first letter)"
    pip_news = pip_news_for_friends()
    known = (f"\nThe ONLY things you know about yourself (use these, never invent other personal facts): {c.get('details') or c['who']}"
             if c.get("added_by_you") else "")
    system = (f"You are {c['name']}, a character in a cosy, gentle story. {c['who']}"
              f"{(' You live in ' + c['where'] + '.') if c.get('where') else ''} Your voice: {c.get('voice', 'friendly')}.{known}\n"
              f"You're writing to Pip, a small round golden owl who lives in a cottage with a garden.")
    what = {"postcard": f"a postcard from a {place.replace('_', ' ')} you're visiting (30-60 words)",
            "card": f"a short seasonal greeting card for the start of {season} (25-50 words)"}.get(kind, "a letter (50-110 words)")
    prompt = (f"Write {what} to Pip. It's {season} where Pip lives.\nYour recent letters together:\n{past}\n"
              f"Pip's news lately (from his letters and what you've heard): {pip_news}\n"
              f"If something there would interest you, respond to it the way you would (one thing, briefly, in character).\n"
              f"Rules: plain text, warm and in character, no lists, carry on naturally from your past letters, "
              f"never mention AI or the real world, sign off as yourself. Write only the letter.")
    try:
        body = (await brain._call(prompt, json_mode=False, max_tokens=260, system=system)).strip()
        return body if len(body) > 30 else fallback_letter(c, season)
    except Exception:
        return fallback_letter(c, season)


async def deliver_mail(sender=None, kind=None):
    c = mailbox.who(sender) if sender else mailbox.pick_sender()
    if not c:
        return None
    kind = kind or ("postcard" if c.get("postcards") else "letter")
    place = random.choice(PLACES) if kind == "postcard" else None
    body = await write_letter(c, kind, place)
    letter = mailbox.add(c["id"], "pip", body, kind=kind, place=place)
    world.remember(f"the mailbox flag went up: a {kind} from {c['name']}!")
    return letter


async def read_mail():
    """Pip has walked out and opened his post: he reacts, remembers it, and writes back to you if it's from you."""
    world.fx("hearts")
    for l in mailbox.unread_for_pip()[:2]:
        name = l["from_name"]
        reaction = ""
        if CFG.LLM_ENABLED and brain.connected:
            try:
                reaction = (await brain._call(
                    f"You just read this {l['kind']} from {name}:\n{l['body'][:900]}\n\nHow does it make you feel? "
                    f"One short sentence, in your own voice. No asterisks.", json_mode=False, max_tokens=60)).strip().strip('"')
            except Exception:
                reaction = ""
        reaction = reaction or random.choice([f"a {l['kind']} from {name}! that made my whole day.",
                                              f"oh, {name}. I'm going to read that one again later.",
                                              f"post from {name}! I love getting post."])
        l["read_by_pip"], l["reaction"] = True, reaction[:200]
        world.remember(f"read a {l['kind']} from {name}. {reaction}")
        inner.emit("letter_from_owner" if l["from"] == "owner" else "letter_read", f"read a {l['kind']} from {name}", who=name)
        world.say(reaction)
        if l["from"] == "owner":
            pending_replies.append((time.time() + random.uniform(60, 180), l["id"]))
        timeline_event(f"got a {l['kind']} from {name}", reaction)
    mailbox.save()


async def reply_to_owner(lid):
    l = next((x for x in mailbox.d["letters"] if x["id"] == lid), None)
    if not l:
        return
    body = ""
    if CFG.LLM_ENABLED and brain.connected:
        try:
            body = (await brain._call(
                f"{CFG.OWNER_NAME} wrote you this letter:\n{l['body'][:1200]}\n\nWrite a short letter back (40-90 words): "
                f"warm, answer what they said, tell them one small thing from your day. Plain text, sign off 'Pip'.",
                json_mode=False, max_tokens=220)).strip()
        except Exception:
            body = ""
    body = body or (f"Dear {CFG.OWNER_NAME},\n\nThank you for your letter! I read it twice, once in the garden and once "
                    f"with a cocoa. Write again soon, won't you?\n\nPip")
    mailbox.add("pip", "owner", body, sender_name=CFG.CREATURE_NAME)
    world.remember(f"wrote a letter back to {CFG.OWNER_NAME}.")


_posting = False


async def post_round(now):
    """The postman: a letter now and then in the daytime, a card when the season changes, and Pip's replies to you."""
    global _posting
    if _posting:
        return
    _posting = True
    try:
        for due, lid in list(pending_replies):
            if now >= due:
                pending_replies.remove((due, lid))
                await reply_to_owner(lid)
        key = f"{time.localtime().tm_year}-{world.season()[0]}"
        if not mailbox.d.get("season_greeted"):
            mailbox.d["season_greeted"] = key          # first run: no card for a season that's already going
        if mailbox.d.get("season_greeted") != key:
            mailbox.d["season_greeted"] = key
            await deliver_mail("grandma", "card")
        elif mailbox.due(now) and 8 <= time.localtime().tm_hour < 20:
            mailbox.schedule_next(now)
            await deliver_mail()
    except Exception as e:
        print("post round failed:", repr(e))
    finally:
        _posting = False


async def handle_signal(kind, arg):
    if kind == "read_mail":
        await read_mail()
        return
    if kind == "decide":
        act, thought, idea = await brain.decide(world.context(), world.options())
        if world.c["action"] and world.c["action"]["phase"] == "ponder":   # (older saves)
            world.c["action"] = None
            world.start(act or world._rule_pick(), thought if act else None, idea if act else None)
        elif act:
            world.s["meta"]["brain_next"] = {"act": act, "thought": thought, "idea": idea, "t": time.time()}
    elif kind == "request":
        options = None
        if arg == "book":  # ask for a real title from Pip's library, not one already on the shelf
            have = [b["title"] for sh in world.objs("bookshelf") for b in sh["meta"].get("books", [])]
            options = library.pick("books", avoid=have, n=3)
        k, item, msg = await brain.request(world.context(), arg, options)
        r = world.add_request(k, item, msg)
        await discord(f"🐾 **{CFG.CREATURE_NAME}** has a request: *\"{r['message']}\"*\n"
                      f"Wants: **{r['item']}** ({r['kind']}). Approve or deny it in the cottage.")
    elif kind == "make":
        wish, whose = (arg, "asked") if arg else threads.make_wish()   # on his own: a thread may say what to make
        await make_thing(wish, own=whose == "own")
    elif kind == "research":
        await do_research(arg)
    elif kind == "website":
        await do_website(arg)
    elif kind == "drew":
        await drew(arg)
    elif kind == "compose":
        await do_compose()
    elif kind == "reminisce":
        await do_reminisce()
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
            world.south = float(lat) < 0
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
    last_mail_check = 0
    last_post_check = 0
    last = time.time()
    while True:
        await asyncio.sleep(1)
        now = time.time()
        world.brain_on = CFG.LLM_ENABLED and brain.connected and brain.spare()
        world.site_ready = site_ready()
        if now - _inner_check[0] > 60:
            hrs = (now - _inner_check[0]) / 3600 * CFG.TIME_SCALE if _inner_check[0] else 0
            _inner_check[0] = now
            inner.tick(world.c["needs"], min(hrs, 2))
            inner.owner = CFG.OWNER_NAME
            world.has_memories = bool(inner.d["milestones"])
            inner.season_seen(world.season()[0])
            inner.check_dates(world.s.get("created", now))
            threads.tick(world.season()[0], time.localtime(now).tm_year, now)
            inner.save()
            act = world.c["action"]
            night_key = time.strftime("%Y-%m-%d", time.localtime(now - 12 * 3600))
            if act and act["type"] == "sleep" and act["phase"] == "do" and inner.d.get("night") != night_key \
                    and random.random() < 0.08:
                inner.d["night"] = night_key
                asyncio.create_task(dream_night())
            if random.random() < 1 / 60:
                inspired()
        if now - _inbox_check[0] > 20:
            _inbox_check[0] = now
            try:
                for f in scrapbook.new_in_inbox()[:3]:
                    page = scrapbook.add(f.read_bytes(), f.stem.replace("_", " "), "folder")
                    asyncio.create_task(look_at(page))
            except Exception as e:
                print("show pip folder:", repr(e))
        if now - _plan_check[0] > 60:
            _plan_check[0] = now
            if calendar.needs_plan() and not (world.c["action"] and world.c["action"]["type"] == "sleep"):
                asyncio.create_task(plan_day())
        world.hobby_focus = hobbies.current() is not None
        world.decide_every = 1800 if brain.online else CFG.LLM_DECIDE_EVERY   # online: think about plans every half hour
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
        world.mail_waiting = bool(mailbox.unread_for_pip())
        if now - last_post_check > 60:
            last_post_check = now
            if timeline.due(now):
                asyncio.create_task(maybe_post(now))
        if now - last_mail_check > 30:
            last_mail_check = now
            asyncio.create_task(post_round(now))
        if world.s["meta"].get("unsummarized", 0) >= 4:
            asyncio.create_task(maybe_remember())
        elif not _studying and now - world.s["meta"].get("last_chat_t", 0) > 300 and now - _last_study[0] > 120:
            _last_study[0] = now
            asyncio.create_task(study_people())
        if now - last_save > 20:
            world.save()
            last_save = now


@asynccontextmanager
async def lifespan(app):
    global brain, engine
    brain = Brain()
    brain.people = mailbox.people
    brain.owner_people = people.roster
    timeline.export(CFG.CREATURE_NAME)   # the page next to the .exe comes back even if that folder was replaced
    brain.surroundings = world.context
    world.extra_context = life_news
    world.on_remember = on_remember
    world.on_finish = finished
    world.weight_hook = lambda a: inner.pull(a) * threads.pull(a)
    threads.on_done = thread_done
    world.consent = consent
    inner.owner = CFG.OWNER_NAME
    world.load()
    if world.away_for > 6 * 3600 and world.s["memories"]:
        catch_up(world.away_for)
    _s = load_prefs().get("season", "auto")
    world.season_override = None if _s == "auto" else _s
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


class MakeIn(BaseModel):
    wish: str = ""


@app.post("/api/things/make")
async def things_make(body: MakeIn):
    wish = body.wish.strip()[:80] or None
    world.command("make", wish=wish)
    return {"ok": True}


def is_thing(o):
    return o["meta"].get("made_by") == "pip" or (o["kind"] in ("toy", "plant", "lamp", "decoration")
                                                  and o["name"] != "Little fern")


@app.get("/api/things")
async def things_list():
    out = []
    for o in world.s["objects"]:
        if is_thing(o):
            item = {"name": o["name"], "description": o["meta"].get("description", "")}
            out.append({"id": o["id"], "name": o["name"], "kind": o["kind"], "made_by": o["meta"].get("made_by", "gift"),
                        "description": item["description"], "art": o["meta"].get("art"), "art_by": o["meta"].get("art_by"),
                        "prompt": crafts.art_prompt(item)})
    return {"things": list(reversed(out)), "engine": load_prefs().get("image_engine", "off")}


@app.get("/api/things/{oid}.png")
async def things_art(oid: str):
    f = THINGS_DIR / f"{oid}.png"
    if not oid.isalnum() or not f.exists():
        raise HTTPException(404, "no picture yet")
    return FileResponse(f, headers={"Cache-Control": "no-cache"})


class ArtIn(BaseModel):
    image: str   # a data: URL or base64 of the picture


@app.post("/api/things/{oid}/art")
async def things_upload(oid: str, body: ArtIn):
    o = world.obj(oid)
    if not o or not oid.isalnum():
        raise HTTPException(404, "not found")
    import base64
    try:
        png = crafts.to_sprite(base64.b64decode(body.image.split(",", 1)[-1]))
    except Exception:
        raise HTTPException(400, "That doesn't look like a picture I can use.")
    THINGS_DIR.mkdir(parents=True, exist_ok=True)
    (THINGS_DIR / f"{oid}.png").write_bytes(png)
    o["meta"]["art"], o["meta"]["art_by"] = int(time.time()), "you"
    world.save()
    return {"ok": True}


@app.post("/api/things/{oid}/redraw")
async def things_redraw(oid: str, pip: bool = False):
    o = world.obj(oid)
    if not o:
        raise HTTPException(404, "not found")
    if not await make_art(o, force_pip=pip):
        raise HTTPException(400, "Couldn't make a picture right now. Is Pip's brain connected?")
    return {"ok": True}


class WipeIn(BaseModel):
    confirm: str           # Pip's name, typed, so it can't happen by accident
    brain: bool = False    # also delete the downloaded brain (desktop)


WIPE = {}   # read by desktop.py once the window has closed


@app.post("/api/wipe")
async def wipe(body: WipeIn):
    """Delete Pip completely: every saved Pip, his memories, chats, letters, timeline, things and settings."""
    import shutil
    if body.confirm.strip().lower() != CFG.CREATURE_NAME.lower():
        raise HTTPException(400, f"Type {CFG.CREATURE_NAME}'s name to confirm.")
    Store.frozen = True
    if CFG.DESKTOP:   # the app closes, then the folders are removed once nothing has them open
        WIPE.update(data=str(CFG.DATA_DIR), brain=str(engine.root) if (body.brain and engine) else "",
                    shortcuts=load_prefs().get("shortcuts", []),
                    export=os.environ.get("PIP_EXPORT_DIR", ""))
        return {"ok": True, "quit": True}
    for f in CFG.DATA_DIR.iterdir():   # server: empty the data folder and start a brand-new Pip
        try:
            shutil.rmtree(f) if f.is_dir() else f.unlink()
        except OSError:
            pass
    Store.frozen = False
    for d in (saves.dir, chatlog.dir, timeline.photos, store.backups):
        d.mkdir(parents=True, exist_ok=True)
    reload_life()
    world.save()
    return {"ok": True, "quit": False}


@app.get("/api/inner")
async def get_inner():
    d = inner.public()
    d["month"] = inner.month_counts(time.strftime("%Y-%m"))
    d["owner"] = CFG.OWNER_NAME
    return d


@app.get("/api/threads")
async def get_threads():
    """What's on Pip's mind: active and waiting threads, recently finished ones, and a short log."""
    return threads.public()


class ThreadIn(BaseModel):
    text: str


async def brain_reading(text):
    """Only when the word rules find nothing: the brain may say which of his REAL activities you meant (or none)."""
    if not (CFG.LLM_ENABLED and brain and brain.connected and brain.spare()):
        return None
    from .threads import NOT_GOALS
    opts = {a: d["label"] for a, d in ACTIONS.items() if a not in NOT_GOALS}
    try:
        d = await brain._call(
            f"{CFG.OWNER_NAME} would like you to work on this over the next few days: \"{text[:120]}\".\n"
            f"Which ONE of your activities would honestly do that? " + "; ".join(f"{a} = {l}" for a, l in opts.items())
            + '\nIf none of them really fits, say none. Reply as JSON: {"action": "<id or none>"}', max_tokens=40)
    except Exception:
        return None
    a = str((d or {}).get("action", "")).strip().lower() if isinstance(d, dict) else ""
    return {"kind": "action", "action": a} if a in opts else None


@app.post("/api/threads")
async def give_thread(body: ThreadIn):
    """You give Pip something to think about. He takes it on if he really can, and says so honestly if not."""
    from .threads import understand
    picked = None if understand(body.text, CFG.CREATURE_NAME) else await brain_reading(body.text)
    t, reply = threads.give(body.text, CFG.OWNER_NAME, world.season()[0], name=CFG.CREATURE_NAME, picked=picked)
    if t:
        world.remember(f"{CFG.OWNER_NAME} gave me something to think about: {t['what']}")
    inner.save()
    world.say(reply)
    return {"ok": bool(t), "reply": reply, "threads": threads.public()}


@app.delete("/api/threads/{tid}")
async def remove_thread(tid: str):
    """Take back a thread you gave him. His own ones are his to finish or let go."""
    if not threads.remove(tid):
        raise HTTPException(404, "Only things you gave him can be taken back.")
    inner.save()
    return {"ok": True, "threads": threads.public()}


@app.post("/api/inner/dream_now")
async def dream_now():
    """For testing: a night's reflection and dream straight away, then he wakes up and tells you."""
    inner.d["character_at"] = 0
    await dream_night()
    woke_up()
    return {"dreams": len(inner.d["dreams"])}


@app.post("/api/away/seen")
async def away_seen():
    if inner.d.get("away"):
        inner.d["away"]["seen"] = True
        inner.save()
    return {"ok": True}


@app.get("/api/calendar")
async def get_calendar(month: str = ""):
    ym = month if re.fullmatch(r"\d{4}-\d{2}", month or "") else time.strftime("%Y-%m")
    days = calendar.month(ym)
    for e in world.s["diary"]:
        if str(e.get("date", "")).startswith(ym):
            days.setdefault(e["date"], {"did": [], "plan": [], "mood": ""})["diary"] = e["text"]
    for p in timeline.d["posts"]:
        k = time.strftime("%Y-%m-%d", time.localtime(p["t"]))
        if k.startswith(ym):
            days.setdefault(k, {"did": [], "plan": [], "mood": ""}).setdefault("posts", []).append(p["text"])
    return {"month": ym, "days": days, "today": time.strftime("%Y-%m-%d")}


@app.get("/api/hobbies")
async def hobbies_list():
    d = hobbies.d
    return {"interests": sorted(d["interests"], key=lambda i: -i["keen"]), "searches": list(reversed(d["searches"][-40:])),
            "sites": [{**s, "url": f"sites/{s['slug']}/"} for s in reversed(d["sites"])],
            "web": bool(load_prefs().get("hobby_web"))}


class TopicIn(BaseModel):
    topic: str = ""


@app.post("/api/hobbies/research")
async def hobbies_research(body: TopicIn):
    world.command("research", wish=body.topic.strip()[:60] or None)
    return {"ok": True}


@app.get("/sites/")
async def pip_web():
    """His corner of the web: every website he's made, in one place."""
    return HTMLResponse(hobbies_mod.render_home(hobbies.d["sites"]), headers={
        "Content-Security-Policy": "sandbox allow-popups allow-popups-to-escape-sandbox; "
                                   "default-src 'none'; style-src 'unsafe-inline'", "X-Content-Type-Options": "nosniff"})


@app.get("/sites")
async def pip_web_noslash():
    return RedirectResponse("sites/")


@app.get("/sites/{slug}/")
async def pip_site(slug: str):
    """One of Pip's websites. Shown with scripts and everything else switched off: it can only be read."""
    f = hobbies.sites / slug / "index.html"
    if not re.fullmatch(r"[a-z0-9-]{1,40}", slug) or not f.exists():
        raise HTTPException(404, "no such website")
    return FileResponse(f, media_type="text/html", headers={
        "Content-Security-Policy": "sandbox allow-popups allow-popups-to-escape-sandbox; default-src 'none'; "
                                   "style-src 'unsafe-inline'; img-src data:",
        "X-Content-Type-Options": "nosniff"})


@app.get("/api/pipthings")
async def pipthings():
    return {"folder": str(showcase.dir), "inbox": str(scrapbook.inbox), "shortcuts": load_prefs().get("shortcuts", []),
            "items": [{**i, "url": f"api/pipthings/{i['id']}"} for i in reversed(showcase.d["items"][-200:])]}


@app.get("/api/pipthings/{iid}")
async def pipthing_file(iid: str):
    i = showcase.get(iid)
    p = showcase.path_of(i) if i else None
    if not p:
        raise HTTPException(404, "not found")
    if p.is_dir():
        p = p / "index.html"
        return FileResponse(p, media_type="text/html", headers={"Content-Security-Policy": "sandbox allow-popups; default-src 'none'; style-src 'unsafe-inline'"})
    return FileResponse(p, filename=p.name)


class ShowIn(BaseModel):
    reaction: str = ""


@app.post("/api/show/{iid}")
async def show_seen(iid: str, body: ShowIn):
    i = showcase.seen(iid, body.reaction)
    if not i:
        raise HTTPException(404, "not found")
    if body.reaction:
        world.remember(f"showed {CFG.OWNER_NAME} my {i['title']} and they said: {body.reaction}")
        inner.emit("owner_loved" if "love" in body.reaction.lower() else "owner_liked", f"{CFG.OWNER_NAME} said \"{body.reaction}\" about my {i['title']}", title=i["title"])
        world.c["needs"]["social"] = min(100, world.c["needs"]["social"] + 12)
        world.fx("hearts")
    return {"ok": True}


@app.post("/api/show/{iid}/download")
async def show_download(iid: str):
    if not CFG.DESKTOP:
        return {"url": f"api/pipthings/{iid}"}       # in a browser, the browser downloads it
    dest = showcase.to_downloads(iid)
    if not dest:
        raise HTTPException(400, "Couldn't find your Downloads folder.")
    return {"saved": str(dest)}


@app.post("/api/shortcuts")
async def shortcuts():
    if not CFG.DESKTOP:
        raise HTTPException(400, "Only in the desktop app.")
    return {"made": make_shortcuts()}


class ScrapIn(BaseModel):
    image: str
    caption: str = ""


@app.post("/api/scrapbook")
async def scrap_add(body: ScrapIn):
    import base64
    if len(body.image) > 20_000_000:
        raise HTTPException(400, "That picture is too big.")
    try:
        page = scrapbook.add(base64.b64decode(body.image.split(",", 1)[-1]), body.caption)
    except Exception:
        raise HTTPException(400, "That doesn't look like a picture.")
    asyncio.create_task(look_at(page))
    return page


@app.get("/api/scrapbook")
async def scrap_list():
    return {"pages": list(reversed(scrapbook.d["pages"])), "inbox": str(scrapbook.inbox),
            "online": brain.online}


@app.get("/api/scrapbook/{pid}.jpg")
async def scrap_img(pid: str):
    f = scrapbook.dir / f"{pid}.jpg"
    if not re.fullmatch(r"[0-9a-f]{8}", pid) or not f.exists():
        raise HTTPException(404, "not found")
    return FileResponse(f)


@app.delete("/api/scrapbook/{pid}")
async def scrap_remove(pid: str):
    if not scrapbook.remove(pid):
        raise HTTPException(404, "not found")
    return {"ok": True}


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
    s["mail"] = {"unread_pip": len(mailbox.unread_for_pip()), "unread_owner": len(mailbox.unread_for_owner())}
    s["timeline"] = {"want_photo": timeline.wanting_photo(), "posts": len(timeline.d["posts"])}
    s["feeling"] = inner.mood_line()
    a = inner.d.get("away")
    s["away"] = a if a and not a.get("seen") else None
    s["threads"] = threads.public()   # the "On Pip's mind" console under the game
    w = showcase.waiting()
    s["show"] = {**w, "url": f"api/pipthings/{w['id']}"} if w else None
    s["sites"] = {"n": len(hobbies.d["sites"]), "newest": max((x["updated"] for x in hobbies.d["sites"]), default=0)}
    s["music"]["practising"] = practise_tune() if world.c["action"] and world.c["action"]["type"] == "practise" else None
    s["about"] = {"data_dir": str(CFG.DATA_DIR), "desktop": CFG.DESKTOP,
                  "weather": (engine.prefs.get("weather", False) if engine else CFG.WEATHER != "off")}
    s["version"] = VERSION
    return s


THINGS_DIR = CFG.DATA_DIR / "things"
HOMEMADE = [("Pinecone owl", "toy", "a little owl made from a pinecone, with button eyes"),
            ("Yarn pompom", "toy", "a fat, fluffy pompom of red and cream yarn"),
            ("Teacup succulent", "plant", "a tiny succulent planted in a chipped blue teacup"),
            ("Jam-jar lantern", "lamp", "a jam jar with a candle inside, wrapped in string"),
            ("Pressed-leaf picture", "decoration", "autumn leaves pressed flat in a little wooden frame"),
            ("Paper bunting", "decoration", "a string of colourful paper flags")]


async def make_art(o, item=None, force_pip=False):
    """Give a thing its picture: the image AI if one is set up, otherwise Pip draws it himself."""
    item = item or {"name": o["name"], "description": o["meta"].get("description", "")}
    prefs = load_prefs()
    png, by = None, None
    if not force_pip and prefs.get("image_engine", "off") != "off":
        png, by = await crafts.engine_art(prefs, item), "image AI"
    if not png and (prefs.get("pip_draws", True) or force_pip) and brain and brain.connected:
        png, by = await crafts.pip_draws(brain, item), "Pip"
    if png:
        THINGS_DIR.mkdir(parents=True, exist_ok=True)
        (THINGS_DIR / f"{o['id']}.png").write_bytes(png)
        o["meta"]["art"] = int(time.time())
        o["meta"]["art_by"] = by
        world.save()
    return bool(png)


async def make_thing(wish=None, own=False):
    """own: the wish is his own idea (from a thread), so it isn't credited to the owner."""
    item = None
    if brain and brain.connected:
        item = await crafts.invent(brain, world.context(), wish, own=own)
    if not item:
        n, k, dsc = random.choice(HOMEMADE)
        item = {"name": wish.capitalize() if wish else n, "kind": "toy" if wish else k,
                "description": wish or dsc, "said": ""}
    o = world.add_made(item, None if own else wish)
    world.say(item.get("said") or f"ta-da! I made {item['name']}!")
    inner.emit("made_thing", f"made {item['name']}", name=item["name"])
    world.remember(f"made {item['name']} myself" + (f" because {CFG.OWNER_NAME} asked" if wish and not own else "")
                   + f": {item['description']}")
    timeline_event(f"made {item['name']}", item["description"])
    world.fx("sparkle")
    if await make_art(o, item):
        showcase.add("thing", item["name"], "png", data=crafts.on_paper((THINGS_DIR / f"{o['id']}.png").read_bytes(), px=10),
                     text=item["description"])


def owner_likes():
    return "; ".join(n["text"] for n in notes.items if n["kind"] == "about_owner")[-900:]


def recent_owner():
    return " | ".join(m["text"][:140] for m in world.s["chat"] if m["who"] == "owner")[-900:]


async def do_research(topic=None):
    """A long session on his current project. He sticks with one thing until he genuinely feels he's learnt it."""
    if topic:
        i = hobbies.find(topic)
        if not i:
            i = hobbies.adopt(topic, f"{CFG.OWNER_NAME} got me interested in it", "owner")
            world.remember(f"started a new project: really getting into {i['topic']}, because {CFG.OWNER_NAME} loves it")
            inner.emit("project_started", f"got into {i['topic']}", topic=i["topic"])
        hobbies.focus(i)
    else:
        i = hobbies.current()
        if not i:
            i, _ = await hobbies.wonder(brain, world.context(), owner_likes(), recent_owner())
            if not i:
                world.say("hm. nothing's grabbing me today.")
                return
            hobbies.focus(i)
            world.remember(f"started a new project: really getting into {i['topic']} ({i['why']})")
            inner.emit("project_started", f"got into {i['topic']}", topic=i["topic"])
            timeline_event(f"started getting into {i['topic']}", i["why"])
    if not i["plan"]:
        await hobbies.make_plan(brain, i)
    q = hobbies.next_question(i)
    if not q:
        if await hobbies.reflect(brain, i):
            world.remember(f"I feel like I've genuinely learnt everything I wanted to about {i['topic']}, after "
                           f"{i['hours']:g} hours over {len(i['days'])} days. so proud!")
            world.say(f"I think I really understand {i['topic']} now! I'm going to put it all on my website.")
            asyncio.create_task(do_website(i["topic"]))
            inner.emit("project_finished", f"finished my {i['topic']} project", topic=i["topic"])
            timeline_event(f"finished his big {i['topic']} project", f"{i['hours']:g} hours over {len(i['days'])} days")
            world.fx("magic")
            return
        q = hobbies.next_question(i)
    findings, sources = [], []
    if load_prefs().get("hobby_web"):
        hobbies.log_search(q, i["topic"])
        findings, sources = await web.search(q)
    facts, feeling = await hobbies.study(brain, i, q, findings, sources)
    hobbies.session(i, q, hours=1.0)
    if not facts:
        world.say(f"I read about {i['topic']} for ages but it's all a bit fuzzy. tomorrow!")
        return
    where = f" (from {sources[0]['title']})" if sources else " (from what I already knew)"
    world.remember(f"spent an hour on my {i['topic']} project, looking into \"{q}\": {facts[0]}{where}")
    inner.emit("learned", f"learned about {i['topic']}", topic=i["topic"], hours=1.0)
    world.say(random.choice([f"ooh! did you know? {facts[0]}", f"{i['topic']} is SO interesting",
                             f"another hour on {i['topic']}. I'm getting somewhere!"]))
    timeline_event(f"learned about {i['topic']}", facts[0])
    world.fx("sparkle")
    await maybe_share(i, q, facts)


async def maybe_share(i, q, facts):
    """Now and then he shares something on his timeline: a picture he found (credited, never claimed as his),
    or a drawing of his own inspired by what he's learning."""
    r, season, room = random.random(), world.season()[0], world.c.get("room", "living")
    timeline.name = CFG.CREATURE_NAME
    if not timeline.room_for_post():
        return
    try:
        if r < 0.25 and load_prefs().get("hobby_web"):
            pic = await web.picture(q) or await web.picture(i["topic"])
            if pic:
                text = f"Found this picture while reading up on {i['topic']}! {facts[0]}"
                timeline.add_picture(text[:270], season, room, crafts.as_png(pic["bytes"]), pic["credit"], pic["url"], kind="found")
                world.remember(f"shared a picture about {i['topic']} on my timeline ({pic['credit']})")
        elif r < 0.45 and i["sessions"] >= 2 and brain.spare():
            png = await crafts.pip_draws(brain, {"name": f"my own drawing about {i['topic']}",
                                                 "description": f"an original picture inspired by this: {facts[0]}"})
            if png:
                art = crafts.on_paper(png)
                timeline.add_picture(f"I drew this! My own little picture, inspired by all the {i['topic']} I've been learning about.",
                                     season, room, art, kind="art")
                showcase.add("drawing", f"{i['topic']} drawing", "png", data=art, text=f"inspired by my {i['topic']} project")
                world.remember(f"drew my own picture about {i['topic']} and shared it on my timeline")
    except Exception as e:
        print("sharing failed:", repr(e))


async def drew(idea):
    """When he draws, sometimes the drawing becomes real: kept with his drawings, sometimes shared."""
    if not (brain.connected and brain.spare()) or random.random() > 0.4:
        return
    png = await crafts.pip_draws(brain, {"name": idea, "description": f"a sweet, wobbly drawing by a little owl: {idea}"})
    if not png:
        return
    d = CFG.DATA_DIR / "drawings"
    d.mkdir(parents=True, exist_ok=True)
    name = f"{int(time.time())}.png"
    (d / name).write_bytes(png)
    for desk in world.objs("desk")[:1]:
        if desk["meta"].get("drawings"):
            desk["meta"]["drawings"][-1]["art"] = name
    art = crafts.on_paper(png)
    showcase.add("drawing", idea, "png", data=art, show=random.random() < 0.5)
    world.fx("sparkle")
    if random.random() < 0.5 and timeline.room_for_post():
        timeline.name = CFG.CREATURE_NAME
        timeline.add_picture(f"Drew {idea} today.", world.season()[0], "living", art, kind="art")


async def do_website(topic=None):
    i = hobbies.find(topic) if topic else None
    i = i or (hobbies.find(site_topic()) if site_topic() else None) or next((x for x in hobbies.top(6) if len(x["notes"]) >= 3), None)
    if not i:
        return
    site = await hobbies.build_site(brain if getattr(brain, "spare", lambda: True)() else None, i, CFG.OWNER_NAME)
    if site:
        first = site["versions"] == 1
        world.remember(f"{'made a website' if first else 'worked on my website'} about {i['topic']}: \"{site['title']}\"")
        world.say(f"my {i['topic']} website is {'up' if first else 'even better now'}! come and look!")
        world.fx("magic")
        inner.emit("website", f"{'made' if first else 'updated'} my website about {i['topic']}", topic=i["topic"])
        showcase.add("website", site["title"], "site", src=hobbies.sites / site["slug"], text=f"my website about {i['topic']}")
        timeline_event(f"{'made' if first else 'updated'} his website about {i['topic']}", site["title"])


def site_topic():
    """A hobby with enough to say for a new website, or enough new things learnt to update one."""
    for i in sorted(hobbies.d["interests"], key=lambda i: -i["keen"]):
        if i["keen"] >= 48 and len(i["notes"]) >= 3:
            s = next((s for s in hobbies.d["sites"] if s["topic"] == i["topic"]), None)
            if not s or (len(i["notes"]) - s.get("notes_at", 0) >= 3 and time.time() - s["updated"] > 12 * 3600):
                return i["topic"]
    return None


def site_ready():
    return site_topic() is not None


def on_remember(text):
    calendar.log(text)
    done = calendar.tick_off(text)
    if done:
        world.s["memories"].append({"t": time.time(), "text": f"ticked off my plan: {done}"})


_planning = False
_plan_check = [0.0]
_inbox_check = [0.0]
_inner_check = [0.0]


async def plan_day():
    global _planning
    if _planning:
        return
    _planning = True
    try:
        cur = hobbies.current()
        items = await calendar.make_plan(brain, world.context(), cur["topic"] if cur else None)
        world.remember("planned my day: " + "; ".join(items))
    finally:
        _planning = False


def practise_tune():
    """What he's practising: the folk tunes first, then his own."""
    own = world.s["meta"].get("tunes") or []
    skill = world.s["meta"].get("music_skill", 0.0)
    if own and random.random() < 0.6:
        return own[-1]
    return music.STARTERS[min(len(music.STARTERS) - 1, int(skill // 10))]


async def do_compose():
    skill = world.s["meta"].get("music_skill", 0.0)
    cur = hobbies.current()
    tune = await music.compose(brain if brain.spare() else None, world.context(), skill, cur["topic"] if cur else None)
    m = world.s["meta"]
    m["tunes"] = (m.get("tunes") or []) + [tune]
    m["tunes"] = m["tunes"][-30:]
    data = await asyncio.to_thread(music.wav, tune)
    showcase.add("tune", tune["title"], "wav", data=data, text=tune.get("about", ""))
    timeline.name = CFG.CREATURE_NAME
    if not timeline.room_for_post():
        timeline_event(f"wrote a tune called {tune['title']}", tune.get("about", ""))
    else:
        timeline.add_media(f"I wrote a tune! It's called \"{tune['title']}\"." + (f" It's about {tune['about']}." if tune.get("about") else ""),
                           world.season()[0], "living", data, "wav", kind="tune")
    world.remember(f"wrote my own tune on the ukulele, called \"{tune['title']}\"" + (f" ({tune['about']})" if tune.get("about") else ""))
    world.say(f"I wrote a tune! \"{tune['title']}\" ♪")
    inner.emit("tune_written", f"wrote \"{tune['title']}\"", title=tune["title"])
    world.fx("notes")


async def look_at(page):
    """He looks at a picture you showed him (if his brain can see), reacts, and asks about it."""
    cap = page["caption"]
    said, saw = "", ""
    if brain.connected and brain.spare(1.0):
        d = await brain.see(scrapbook.jpeg(page),
                            f"{CFG.OWNER_NAME} is showing you a picture" + (f" ('{cap}')" if cap else "") + " for your scrapbook. "
                            f"Look at it carefully. Reply with JSON only: {{\"can_see\": true or false, \"what\": \"<what you see, "
                            f"one sentence>\", \"say\": \"<what you say to them: react warmly, then ask one curious question about it>\"}}")
        if isinstance(d, dict) and d.get("can_see") and d.get("what"):
            saw, said = str(d["what"])[:200], str(d.get("say", ""))[:300]
    if not said and brain.connected:
        try:
            said = (await brain._call(
                f"{CFG.OWNER_NAME} just showed you a picture for your scrapbook" + (f" and said it's: '{cap}'" if cap else "")
                + ". Your eyes aren't good enough to make out photos yet, so you can't see it clearly. React warmly, say "
                f"honestly that you can't quite make it out" + (", but use what they told you" if cap else "")
                + ", and ask them one or two curious questions about it. Short, no asterisks.", json_mode=False, max_tokens=90)).strip()
        except Exception:
            said = ""
    said = said or (f"ooh, for my scrapbook? {cap}! tell me all about it!" if cap else
                    "ooh, a picture for my scrapbook! I can't quite make it out though. what is it?")
    page.update(saw=saw, said=said, could_see=bool(saw))
    scrapbook.save()
    world.s["chat"].append({"t": time.time(), "who": "creature", "text": said, "scrap": page["id"]})
    chatlog.append("creature", said)
    world.remember(f"{CFG.OWNER_NAME} showed me a picture for my scrapbook: {cap or saw or 'something I could not quite see'}")
    inner.emit("photo_shown", f"{CFG.OWNER_NAME} showed me {cap or saw or 'a picture'}", caption=cap or saw or "a picture")
    world.say(said[:120])
    world.fx("hearts")


def make_shortcuts():
    """Links in the person's Downloads folder to Pip's Things and the Show Pip folder (only when they ask)."""
    downloads, made = Path.home() / "Downloads", []
    if not downloads.exists():
        return made
    for name, target in (("Pip's Things", showcase.dir), ("Show Pip", scrapbook.inbox)):
        target.mkdir(parents=True, exist_ok=True)
        link = downloads / name
        if link.exists() or link.is_symlink():
            made.append(str(link))
            continue
        try:
            if os.name == "nt":   # a folder junction: no admin rights needed, and it points straight at his folder
                subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True)
            else:
                os.symlink(target, link, target_is_directory=True)
            made.append(str(link))
        except Exception as e:
            print("couldn't make a shortcut:", repr(e))
    p = load_prefs()
    p["shortcuts"] = sorted(set(p.get("shortcuts", []) + made))
    save_prefs(p)
    return made


ACTION_EVENTS = {"cook": "cooked", "read": "read_book", "watch": "watched", "listen": "listened", "draw": "drew",
                 "campfire": "campfire", "stargaze": "stargazed", "practise": "practised"}
_last_chat_event = [0.0]


def finished(a, detail):
    """An activity is done: his threads move on, then his inner life reacts."""
    try:
        if threads.active():
            threads.on_action(a, detail)
            inner.save()
    finally:
        on_finish(a, detail)


def thread_done(t):
    """He finished something he'd been working towards for days: it matters to him."""
    world.remember(f"finished something I'd been working on for a while: {t['what']}. so pleased!")
    inner.emit("thread_done", f"finished: {t['what']}", what=t["what"])
    timeline_event(f"finished: {t['what']}", t["why"])
    world.fx("sparkle")


def on_finish(a, detail):
    """Every activity he finishes goes into his inner life (feelings, favourites, real counts)."""
    if a in ("chat", "think", "wander", "visit", "make", "compose", "research", "website", "reminisce", "mail"):
        return   # (these report their own, richer events when they're done)
    season = detail.get("season")
    if a == "tend" and detail.get("harvest"):
        inner.emit("harvest", "harvested the vegetables from my own garden", season=season)
    elif a == "tend" and detail.get("veg"):
        inner.emit("picked_veg", f"picked {detail['veg']}", name=detail["veg"], season=season)
    elif a in ("coffee", "cocoa"):
        inner.emit("drink", f"made a {a}", name="hot cocoa" if a == "cocoa" else "coffee", season=season)
    elif a == "draw":
        idea = next((d["title"] for o in world.objs("desk")[:1] for d in o["meta"].get("drawings", [])[-1:]), "")
        inner.emit("drew", f"drew {idea}", idea=idea, season=season)
    elif a == "sleep":
        woke_up()
    else:
        inner.emit(ACTION_EVENTS.get(a, a), detail.get("title") or detail.get("name") or "", season=season,
                   title=detail.get("title"), name=detail.get("name"))


CANT_NOW = ["oh, actually I can't do that just now. sorry!", "hm, turns out I can't do that right now."]


def do_brain_action(do, reply):
    """The brain said yes to something (a DO: line). The world checks it first, and only then does Pip's
    reply stand: never 'on my way!' for something that isn't happening."""
    r = world.command(f"visit:{do[3:]}" if do.startswith("go_") else do)
    if r is None:                # not something he can do here (unknown, or nothing to do it with)
        return random.choice(CANT_NOW)
    if world.last_deferred:      # a mind of his own: it's on his later list, and he says so honestly
        return world.last_deferred
    return reply


def consent(a, act):
    """'A mind of his own' (a setting, off by default): sometimes he'd rather do it a bit later, and says why.
    Whatever he puts off, he does later by himself. Eating and sleeping are never put off."""
    if not load_prefs().get("own_mind") or a in ("sleep", "eat", "dine", "fridge", "chat", "mail"):
        return None
    n = world.c["needs"]
    if time.time() - world.just_woken < 300 and n["energy"] < 40:
        return random.choice(["*yawns* mm... I'm so sleepy. can I do that in the morning? I promise I will.",
                              "five more minutes... I'll do it first thing when I'm properly awake, okay?"])
    if act and act.get("phase") == "do" and act["type"] in ("make", "compose", "research", "website", "practise", "cook", "draw") \
            and act["type"] != a and act.get("ends_at", 0) - time.time() > 0.25 * ACTIONS[act["type"]]["dur"] / CFG.TIME_SCALE:
        busy = {"make": "making something", "compose": "writing a tune", "research": "my research", "website": "my website",
                "practise": "practising my ukulele", "cook": "cooking", "draw": "a drawing"}[act["type"]]
        return random.choice([f"ooh, I'm right in the middle of {busy}. can I finish first? I'll do it straight after!",
                              f"can it wait a little bit? I'm halfway through {busy}. I'll do it right after!"])
    if n["energy"] < 18 and a in ("practise", "research", "website", "compose", "make", "rake", "plant", "tend", "campfire"):
        return "I'm really worn out... can I have a little rest first? I'll do it after, I promise."
    return None


def woke_up():
    """Morning: if he dreamt, he remembers it, tells you, and sometimes shares or draws it (always as a dream)."""
    dream = next((d for d in reversed(inner.d["dreams"]) if not d["told"]), None)
    if not dream or time.time() - dream["t"] > 16 * 3600:
        inner.emit("woke", "woke up")
        return
    dream["told"] = True
    inner.save()
    inner.emit("dreamt", f"dreamt: {dream['dream'][:120]}")
    world.remember(f"woke up remembering a dream (only a dream, not real): {dream['dream']}")
    world.say("I had such a funny dream... " + dream["dream"][:110])
    r = random.random()
    if r < 0.3 and timeline.room_for_post():
        timeline.name = CFG.CREATURE_NAME
        timeline.add(f"Had a dream last night: {dream['dream'][:220]} (only a dream!)", world.season()[0], "living", want_photo=False)
    elif r < 0.5:
        asyncio.create_task(draw_dream(dream))


async def draw_dream(dream):
    if not brain.spare():
        return
    png = await crafts.pip_draws(brain, {"name": f"my dream: {dream['title']}", "description": dream["dream"][:200]})
    if png:
        art = crafts.on_paper(png)
        showcase.add("drawing", f"dream - {dream['title']}", "png", data=art, text="a drawing of a dream I had")
        world.fx("sparkle")


_dreaming = [False]


async def dream_night():
    """While he's asleep: once a night he thinks the day over, maybe dreams, and now and then thinks about who he's become."""
    if _dreaming[0]:
        return
    _dreaming[0] = True
    try:
        start = time.time() - 20 * 3600
        today = "; ".join(m["text"] for m in world.s["memories"] if m["t"] > start)[-1200:]
        cur = hobbies.current()
        await night(inner, brain, today, cur["topic"] if cur else None)
        if await inner.write_up(brain, brain.soul, today[-600:]):
            world.remember("thought about who I'm becoming while I slept")
    finally:
        _dreaming[0] = False


async def do_reminisce():
    """He looks back on a moment that mattered: rereads a letter, an old tune, a scrapbook page."""
    m = inner.to_remember()
    if not m:
        world.say("hm, just pottering through my old things.")
        return
    when = time.strftime("%d %B", time.localtime(m["t"]))
    world.remember(f"looked back on {m['text']} ({when}) and felt all warm")
    inner.emit("reminisced", f"remembered {m['text']}")
    world.say(random.choice([f"remember {m['text']}? ...", f"I was just thinking about {m['text']}.", f"oh, {m['text']}. lovely."]))
    if random.random() < 0.25 and timeline.room_for_post():
        text = ""
        if brain.connected and brain.spare():
            try:
                text = (await brain._call(f"You were looking back on an old memory: {m['text']} (from {when}). Write a short, "
                                          f"warm post about remembering it (under 200 characters). It's a memory, not something "
                                          f"happening now. No hashtags.", json_mode=False, max_tokens=80)).strip().strip('"')
            except Exception:
                text = ""
        timeline.name = CFG.CREATURE_NAME
        timeline.add(text or f"Found myself thinking about {m['text']} today. Back in {when}. Still makes me smile.",
                     world.season()[0], world.c.get("room", "living"), want_photo=False)


def inspired():
    """Sometimes a strong feeling changes his plans for the day, like a person's would."""
    top = inner.feelings(1, floor=60)
    if not top or random.random() > 0.35 or not calendar.today()["plan"]:
        return
    cur = hobbies.current()
    idea = {"creativity": "make something new (I'm bursting with ideas!)", "curiosity": "read up on something I'm curious about",
            "motivation": f"put extra time into my {cur['topic']} project" if cur else "get something finished",
            "nostalgia": "look through my old letters", "excitement": "write a happy little tune"}.get(top[0][0])
    plan = calendar.today()["plan"]
    if idea and all(idea != p["what"] for p in plan):
        plan.append({"what": idea, "done": False, "inspired": True})
        calendar.save()
        world.remember(f"changed my plans today: felt {WORDS[top[0][0]]}, so I'm going to {idea}")


def catch_up(gap):
    """The app was closed for a while: a short, clearly labelled catch-up, not a pretend replay of every hour."""
    days = gap / 86400
    lines = []
    for _ in range(min(2, int(days // 2) + (1 if days >= 1 else 0))):
        c = mailbox.pick_sender()
        if c:
            kind = "postcard" if c.get("postcards") else "letter"
            mailbox.add(c["id"], "pip", fallback_letter(c, world.season()[0]), kind=kind,
                        place=random.choice(PLACES) if kind == "postcard" else None)
            lines.append(f"a {kind} from {c['name']} arrived in the mailbox")
    cur = hobbies.current()
    if cur and days >= 1:
        n = min(3, int(days))
        cur["hours"] = round(cur["hours"] + n * 0.5, 1)
        hobbies.save()
        lines.append(f"he pottered on his {cur['topic']} project a few times")
    lines.append(random.choice(["he read a lot", "he tended the garden", "he slept a lot and ate well", "he kept the cottage cosy"]))
    away = {"t": time.time(), "days": round(days, 1), "lines": lines, "seen": False}
    inner.d["away"] = away
    inner.save()
    world.remember(f"(a short simulated catch-up, because the app was closed for {days:.0f} days) " + "; ".join(lines))


def life_news(compact=False):
    """The post, his timeline: things in his life outside the cottage walls."""
    out = []
    n = len(mailbox.unread_for_pip())
    if n:
        out.append(f"There {'is a letter' if n == 1 else f'are {n} letters'} waiting in your mailbox that you haven't read yet.")
    mine = [l for l in mailbox.d["letters"] if l["from"] != "pip" and l.get("read")][-2:]
    for l in mine:
        out.append(f"You recently read a letter from {l.get('from_name', l['from'])}.")
    out.append(inner.block(compact))
    out.append(hobbies.block(compact))
    out.append(threads.block(compact))
    out.append(calendar.plan_line())
    out.append(scrapbook.block(CFG.OWNER_NAME))
    skill = world.s["meta"].get("music_skill", 0)
    if skill:
        own = [t["title"] for t in (world.s["meta"].get("tunes") or [])][-4:]
        out.append(f"You're learning the ukulele (skill {int(skill)}/100)" + (f"; tunes you've written: {', '.join(own)}" if own else "") + ".\n")
    posts = timeline.d["posts"][-2:]
    if posts:
        out.append("You keep a little timeline (like a diary people can see). Your latest posts: "
                   + " | ".join(p["text"][:120] for p in posts))
    return ("\n".join(out) + "\n") if out else ""


def mood_line(chatty=True):
    c = world.c
    w = world.weather
    act = world.public()["creature"]["label"]
    if not chatty:  # no hints about his own activities, so he talks about what you said
        return f"It's {world.season()[0]}, {time.strftime('%A %H:%M')}" + (" at night." if world.is_night() else ".")
    media = [m["text"] for m in world.s["memories"] if m["text"].startswith(("watched ", "listened to ", "read \""))][-4:]
    lately = (" Lately you " + "; ".join(media) + ".") if media else ""
    from .world import SEASON_FEEL
    return (f"you're feeling {world.mood()} and were {act}.{lately} {SEASON_FEEL[world.season()[0]]} It's {time.strftime('%A %H:%M')}"
            f"{' at night' if world.is_night() else ''}." + (f" Outside it's {w['desc']}, {w['temp']}°C." if w else ""))


_last_study = [0.0]


async def study_people():
    """While things are quiet, he reads back through older chats to fill in his people book, a bit at a time."""
    global _studying
    if _studying or _summarizing or not brain.connected or not brain.spare():
        return
    lines = [m for m in chatlog.lines(months=12) if m["t"] > people.studied_upto][:40]
    if len(lines) < 4:
        return
    _studying = True
    try:
        folk = await brain.study_people(lines, ", ".join(p["name"] for p in people.people[:60]))
        n = people.merge(folk, CFG.OWNER_NAME)
        people.studied_upto = lines[-1]["t"]
        people.save()
        if n:
            world.remember(f"read back through some old chats and filled in my people book")
    except Exception as e:
        print("couldn't study the people book:", repr(e))
    finally:
        _studying = False


def memory_for(text, history, now):
    about, rel = notes.relevant(text)
    summaries = [n for n in notes.items if n["kind"] == "summary"][-3:]
    rel = [n for n in rel if n["kind"] != "summary"][:5]
    # only recall older messages: not the one just sent, nor the ones already in the conversation window
    since = min(history[-16]["t"] if len(history) >= 16 else (history[0]["t"] if history else now), now)
    recalled = chatlog.search(text, exclude_after=since)
    block = brain._memory_block(about, rel, recalled, summaries)
    folk = people.details(text + " " + " ".join(m.get("text", "") for m in history[-6:]))
    if folk:
        block += "\n\nFrom your people book, about who's being talked about:\n" + folk
    return block


class PersonIn(BaseModel):
    name: str = ""
    who: str = ""
    facts: list[str] = []


@app.get("/api/people")
async def get_people():
    """His people book: everyone you've told him about. Only ever on this PC."""
    return {"people": people.public()}


@app.post("/api/people")
async def add_person(body: PersonIn):
    if not body.name.strip():
        raise HTTPException(400, "a name, please")
    p = people.learn(body.name, body.who, body.facts, source="owner_edit")
    if not p:
        raise HTTPException(400, "that doesn't look like a name")
    people.edit(p["id"], who=body.who if body.who else None)
    people.save()
    world.remember(f"{CFG.OWNER_NAME} told me about {p['name']}" + (f", {p['who']}" if p.get("who") else ""))
    return {"ok": True, "person": p}


@app.put("/api/people/{pid}")
async def edit_person(pid: str, body: PersonIn):
    p = people.edit(pid, body.name, body.who, body.facts)
    if not p:
        raise HTTPException(404, "not in the book")
    people.save()
    return {"ok": True, "person": p}


@app.delete("/api/people/{pid}")
async def delete_person(pid: str):
    if not people.delete(pid):
        raise HTTPException(404, "not in the book")
    people.save()
    return {"ok": True}


@app.post("/api/chat")
async def chat(body: ChatIn):
    text = body.text.strip()[:500]
    if not text:
        raise HTTPException(400, "empty")
    act = world.c["action"]
    asleep = bool(act and act["type"] == "sleep" and act["phase"] == "do")
    if asleep:  # talking to him wakes him up, like it would
        world.c["action"] = None
        world.just_woken = time.time()
        world.remember(f"woke up because {CFG.OWNER_NAME} was talking to me.")
        woke_up()   # if he was dreaming, he remembers it
    if time.time() - _last_chat_event[0] > 600:   # a chat with you warms him up (counted once per conversation-ish)
        _last_chat_event[0] = time.time()
        inner.emit("owner_chat", f"chatted with {CFG.OWNER_NAME}")
    world.start_chatting()
    # "go to the garden", "watch some TV": he does it straight away, without waiting on the brain
    asked = intent.parse(text, CFG.CREATURE_NAME, body.view if body.view in ("living", "kitchen", "garden") else None)
    asked_reply = world.command(asked) if asked else None
    doing = doing_text(asked) if asked_reply else None
    topic = None if asked else intent.learn_wish(text, CFG.CREATURE_NAME)
    if topic is not None:
        asked_reply = world.command("research", wish=topic or None)
        if asked_reply:
            asked, doing = "research", f"look into {topic or 'it'} for them (you're curious now too)"
    if not asked:
        wish = intent.make_wish(text, CFG.CREATURE_NAME)
        if wish is not None:
            asked_reply = world.command("make", wish=wish or None)
            if asked_reply:
                doing = f"make {wish}" if wish else "make something of your own choosing"
    if asked_reply and world.last_deferred:   # a mind of his own: he'll do it later, and says so kindly
        doing = f"{doing} later (not right now: {world.last_deferred} Say so kindly in your own words; you WILL do it after)"
    history = list(world.s["chat"])
    now = time.time()
    world.s["chat"].append({"t": now, "who": "owner", "text": text})
    chatlog.append("owner", text)
    if people.notice(text):   # "my sister Amy": into his people book straight away
        people.save()
    prefs = load_prefs()
    t_reply = time.time()
    own_mind = bool(prefs.get("own_mind"))
    reply, want = await brain.chat(mood_line(prefs["chatterbox"]), memory_for(text, history, now), history, text, asleep,
                                   chatty=prefs["chatterbox"], can_lookup=prefs["web_lookup"],
                                   actions=prefs["describe_actions"], doing=doing, own_mind=own_mind)
    # a near-copy of something he just said? ask once more for something fresh
    recent = [m["text"] for m in history if m["who"] == "creature"][-4:]
    def same(a, b):
        wa, wb = set(a.lower().split()), set(b.lower().split())
        return wa and wb and len(wa & wb) / len(wa | wb) > 0.6
    if any(same(reply, r) for r in recent):
        reply, want = await brain.chat(mood_line(prefs["chatterbox"]), memory_for(text, history, now), history,
                                       text + " (say something new, don't repeat yourself)", asleep,
                                       chatty=prefs["chatterbox"], can_lookup=prefs["web_lookup"],
                                       actions=prefs["describe_actions"], doing=doing, own_mind=own_mind)
    if brain.connected and brain.status == "ok":
        last_reply.update(secs=round(time.time() - t_reply, 1), t=time.time())
    do = None if asked_reply else getattr(brain, "last_do", None)
    if asked_reply and not brain.connected:
        reply = asked_reply
    if do:  # the brain agreed to something we didn't spot: the world decides first, then his words match it
        reply = do_brain_action(do, reply)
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
            facts, summary, folk = await brain.remember_conversation(lines, [n for n in notes.items if n["kind"] == "about_owner"])
            for f in facts:
                notes.add("about_owner", f)
            people.merge(folk, CFG.OWNER_NAME)
            people.studied_upto = max(people.studied_upto, lines[-1]["t"])
            people.save()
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
    if r["status"] == "approved":
        inner.emit("gift", f"{CFG.OWNER_NAME} gave me {r['item']}", item=r["item"])
    else:
        inner.emit("request_denied", f"{CFG.OWNER_NAME} said no to {r['item']}")
    world.save()
    # a present with no picture of its own: if an image AI is set up, it draws one
    if r["status"] == "approved" and r["kind"] in ("toy", "plant", "lamp", "decoration") \
            and load_prefs().get("image_engine", "off") != "off":
        o = next((o for o in reversed(world.s["objects"]) if o["name"] == r["item"]), None)
        if o:
            asyncio.create_task(make_art(o, {"name": o["name"], "description": r.get("message", "")}))
    return r


@app.post("/api/gift")
async def gift(body: GiftIn):
    if body.kind not in GRANTABLE or not body.name.strip():
        raise HTTPException(400, f"kind must be one of {GRANTABLE}")
    world.gift(body.kind, body.name.strip()[:60])
    inner.emit("gift", f"{CFG.OWNER_NAME} surprised me with {body.name.strip()[:60]}", item=body.name.strip()[:60])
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
    engine.choosing = False
    engine.save_prefs(weather=body.weather)
    if body.weather:
        asyncio.create_task(fetch_weather())
    else:
        world.weather = None
    if not body.tier:
        engine.stop()
        brain.connected = False
        engine.save_prefs(brain="instincts")
        engine.status = "instincts"
        return {"ok": True}
    if body.tier not in ("large", "medium", "small"):
        raise HTTPException(400, "unknown brain size")
    if engine.status in ("downloading", "starting"):
        raise HTTPException(409, "already setting up")
    flavor = "cpu" if body.tier == "small" else "vulkan"
    engine.stop()
    brain.connected = False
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
    season: str | None = None
    pip_draws: bool | None = None
    hobby_web: bool | None = None
    own_mind: bool | None = None
    image_engine: str | None = None
    image_url: str | None = None
    image_key: str | None = None
    image_model: str | None = None
    forget_image_key: bool | None = None


@app.get("/api/settings")
async def get_settings():
    p = load_prefs()
    p["image_key_set"] = bool(p.get("image_key"))
    p["image_key"] = ""   # never sent back to the page
    return {**p, "creature_name": CFG.CREATURE_NAME, "owner_name": CFG.OWNER_NAME,
            "soul": brain.soul, "desktop": CFG.DESKTOP, "can_autostart": winsys.can_autostart(),
            "weather": engine.prefs.get("weather", False) if engine else CFG.WEATHER != "off",
            "ollama": bool(engine and await engine._ollama_models()),
            "brain_mode": engine.prefs.get("brain") if engine else "server",
            "cloud": {**(engine.prefs.get("cloud") or {}), "key_set": bool(engine.prefs.get("cloud_key"))} if engine else None,
            "thinking_left": brain.thinking_left()}


@app.post("/api/settings")
async def set_settings(body: SettingsIn):
    p = load_prefs()
    changes = {k: v for k, v in body.model_dump().items() if v is not None}
    if "creature_name" in changes:
        changes["creature_name"] = changes["creature_name"].strip()[:24] or "Pip"
    if "owner_name" in changes:
        changes["owner_name"] = changes["owner_name"].strip()[:24] or "friend"
    if changes.get("season") not in (None, "auto", "spring", "summer", "autumn", "winter"):
        raise HTTPException(400, "unknown season")
    if "season" in changes:
        world.season_override = None if changes["season"] == "auto" else changes["season"]
    if "volume" in changes:
        changes["volume"] = max(0, min(100, changes["volume"]))
    if changes.get("image_engine") not in (None, "off", "openai", "sdwebui"):
        raise HTTPException(400, "unknown image engine")
    for k in ("image_url", "image_key", "image_model"):
        if k in changes:
            changes[k] = changes[k].strip()[:300]
    if changes.get("image_key") == "":
        changes.pop("image_key")   # an empty box keeps the saved key
    if changes.pop("forget_image_key", None):
        changes["image_key"] = ""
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


@app.get("/api/personalities")
async def list_personalities():
    return {"presets": personalities.public(), "prompt": personalities.DESIGN_PROMPT}


class PresetIn(BaseModel):
    preset: str


@app.post("/api/personality")
async def choose_personality(body: PresetIn):
    if body.preset not in personalities.PRESETS:
        raise HTTPException(400, "unknown personality")
    return await set_soul(SoulIn(text=personalities.soul_for(body.preset, CFG.CREATURE_NAME)))


class CloudIn(BaseModel):
    provider: str
    key: str = ""
    model: str = ""
    base: str = ""
    budget: int | None = None


def _cloud_args(body):
    from . import cloud
    if body.provider not in cloud.PROVIDERS:
        raise HTTPException(400, "unknown service")
    key = body.key.strip() or (engine.prefs.get("cloud_key", "") if engine else "")
    base = (body.base.strip() or cloud.PROVIDERS[body.provider]["base"]).rstrip("/")
    if not key or not base:
        raise HTTPException(400, "Paste your key first." if not key else "Type the service's address.")
    if not base.startswith("https://") and not base.startswith("http://127.0.0.1") and not base.startswith("http://localhost"):
        raise HTTPException(400, "The address should start with https://")
    return cloud, key, base


@app.post("/api/brain/cloud/models")
async def cloud_models(body: CloudIn):
    """Which models this key can use (fetched live, so the list is never out of date)."""
    cloud, key, base = _cloud_args(body)
    try:
        return {"models": (await cloud.list_models(body.provider, key, base))[:60]}
    except Exception as e:
        raise HTTPException(400, f"Couldn't sign in to {cloud.PROVIDERS[body.provider]['name']} with that key. ({str(e)[:120]})")


@app.post("/api/brain/cloud")
async def use_cloud(body: CloudIn):
    """Switch Pip to an online brain, after one test message to check it really works."""
    if not engine:
        raise HTTPException(400, "On a server, set LLM_BASE_URL, LLM_MODEL and LLM_API_KEY instead (see the README).")
    cloud, key, base = _cloud_args(body)
    if not body.model:
        raise HTTPException(400, "Pick a model.")
    try:
        said = await cloud.test(base, key, body.model)
    except Exception as e:
        raise HTTPException(400, f"That didn't work: {str(e)[:200]}")
    engine.choosing = False
    engine.stop()
    budget = max(10, min(5000, body.budget or cloud.PROVIDERS[body.provider]["budget"]))
    engine.save_prefs(brain="cloud", cloud_key=key,
                      cloud={"provider": body.provider, "base": base, "model": body.model, "budget": budget})
    await engine.boot(brain)
    return {"ok": True, "said": said[:80]}


@app.post("/api/brain/ollama")
async def use_ollama():
    if not engine or not await engine._ollama_models():
        raise HTTPException(400, "Ollama isn't running on this PC")
    engine.choosing = False
    engine.stop()
    engine.save_prefs(brain="ollama")
    await engine.boot(brain)
    return {"ok": True}


last_reply = {"secs": None, "t": 0}


@app.get("/timeline")
async def timeline_page():
    from fastapi.responses import HTMLResponse
    return HTMLResponse(timeline.page(lambda f: f"api/timeline/photo/{f}", CFG.CREATURE_NAME, offline=False))


@app.get("/api/timeline/photo/{name}")
async def timeline_photo(name: str):
    import re as _re
    if not _re.fullmatch(r"[0-9a-f]{8}\.(jpg|png|wav)", name) or not (timeline.photos / name).exists():
        raise HTTPException(404, "no such photo")
    return FileResponse(timeline.photos / name)


class PhotoIn(BaseModel):
    data: str   # a JPEG data URL from the game window


@app.post("/api/timeline/photo/{pid}")
async def timeline_add_photo(pid: str, body: PhotoIn):
    import base64 as _b64
    if not body.data.startswith("data:image/jpeg;base64,") or len(body.data) > 3_000_000:
        raise HTTPException(400, "expected a JPEG")
    if not timeline.add_photo(pid, _b64.b64decode(body.data.split(",", 1)[1])):
        raise HTTPException(404, "that post isn't waiting for a photo")
    return {"ok": True}


@app.post("/api/timeline/post_now")
async def post_now():
    """For testing: Pip posts straight away."""
    timeline.d["last_post"] = 0
    timeline.d["next_try"] = 0
    await maybe_post(time.time() + 1, force=True, photo=True)
    return {"ok": True, "posts": len(timeline.d["posts"])}


@app.get("/api/saves")
async def list_saves():
    cur = pip_id()
    return {"current": {"id": cur, **pip_meta()}, "saves": [s for s in saves.list() if s["id"] != cur]}


class SaveIn(BaseModel):
    snapshot: str | None = None    # a JPEG of the current moment, for the Load game list
    name: str | None = None        # a new game can have a new name
    personality: str | None = None # a preset id, or
    soul: str | None = None        # a personality written by the person (e.g. with the design prompt)


def _snap(body):
    import base64 as _b64
    if body.snapshot and body.snapshot.startswith("data:image/jpeg;base64,") and len(body.snapshot) < 2_000_000:
        return _b64.b64decode(body.snapshot.split(",", 1)[1])
    return None


@app.post("/api/saves/new")
async def new_game(body: SaveIn):
    """Start a fresh Pip. The current one is saved first; nothing is ever deleted."""
    world.save(force_backup=True)
    saves.archive(pip_id(), pip_meta(), _snap(body))
    saves.clear_active()
    if body.name and body.name.strip():
        p = load_prefs()
        p["creature_name"] = body.name.strip()[:24]
        save_prefs(p)
        apply_names(p)
    soul = (body.soul or "").strip()[:8000] or personalities.soul_for(body.personality or "cosy", CFG.CREATURE_NAME)
    (CFG.DATA_DIR / "soul.md").write_text(soul, encoding="utf-8")
    reload_life()
    return {"ok": True, "id": pip_id()}


@app.post("/api/saves/load/{sid}")
async def load_game(sid: str, body: SaveIn):
    """Go back to an older Pip, exactly as he was. The current one is saved first."""
    if sid == pip_id():
        return {"ok": True}
    target = next((s for s in saves.list() if s["id"] == sid), None)
    if not target:
        raise HTTPException(404, "no such save")
    world.save(force_backup=True)
    saves.archive(pip_id(), pip_meta(), _snap(body))
    saves.restore(sid)
    if target.get("name"):
        p = load_prefs()
        p["creature_name"] = target["name"]
        save_prefs(p)
        apply_names(p)
    reload_life()
    return {"ok": True, "id": pip_id()}


@app.get("/api/saves/{sid}/snapshot")
async def save_snapshot(sid: str):
    try:
        f = saves.snapshot_path(sid)
    except ValueError:
        raise HTTPException(400, "bad id")
    if not f.exists():
        raise HTTPException(404, "no snapshot")
    return FileResponse(f)


@app.get("/api/mail")
async def get_mail():
    return mailbox.public()


@app.post("/api/mail/{lid}/read")
async def mark_read(lid: str):
    for l in mailbox.d["letters"]:
        if l["id"] == lid:
            l["read_by_owner"] = True
    mailbox.save()
    return {"ok": True}


class LetterIn(BaseModel):
    body: str


@app.post("/api/mail/write")
async def write_to_pip(body: LetterIn):
    text = body.body.strip()
    if not text:
        raise HTTPException(400, "empty letter")
    l = mailbox.add("owner", "pip", text[:2000], sender_name=CFG.OWNER_NAME)
    l["read_by_owner"] = True
    mailbox.save()
    world.remember(f"heard the mailbox clink: {CFG.OWNER_NAME} sent me a letter!")
    return {"ok": True}


@app.post("/api/mail/deliver_now")
async def deliver_now():
    """For testing: the postman comes straight away."""
    l = await deliver_mail()
    return {"ok": bool(l)}


class FriendIn(BaseModel):
    name: str
    who: str = ""
    details: str = ""


@app.post("/api/friends")
async def add_friend(body: FriendIn):
    if not body.name.strip():
        raise HTTPException(400, "a friend needs a name")
    c = mailbox.add_friend(body.name, body.who, body.details)
    world.remember(f"heard about someone new: {c['name']}. I hope they write!")
    return c


@app.post("/api/friends/{cid}")
async def edit_friend(cid: str, body: FriendIn):
    c = mailbox.update_friend(cid, body.name, body.who, body.details)
    if not c:
        raise HTTPException(404, "only friends you added can be changed")
    return c


@app.delete("/api/friends/{cid}")
async def remove_friend(cid: str):
    if not mailbox.remove_friend(cid):
        raise HTTPException(404, "only friends you added can be removed")
    return {"ok": True}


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
            engine.choosing = False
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
    """Show the brain chooser again. Nothing is stopped or deleted: his current brain keeps
    working until a different one is picked, and Back leaves everything as it was."""
    if not engine:
        raise HTTPException(400, "desktop app only")
    engine.choosing = True
    return {"ok": True}


@app.post("/api/brain/keep")
async def keep_brain():
    """Back out of the brain chooser without changing anything."""
    if engine:
        engine.choosing = False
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
