"""The world: a one-room cottage, its objects, and the creature living in it.

All game rules live here. The LLM never mutates state directly; it only picks
from options this module offers, and this module applies the results.
"""
import random
import time
import uuid

from . import library, places
from .config import CFG, now_local

W, H = 12, 8          # room size in tiles
FLOOR_TOP = 2         # rows 0-1 are wall
NEEDS = ("energy", "hunger", "fun", "social")
DECAY = {"energy": 0.30, "hunger": 0.45, "fun": 0.70, "social": 0.25}  # points per real minute
SLEEP_GAIN = 2.5   # energy back per real minute asleep: a nap from "exhausted" to "fresh" takes about half an hour
GRANTABLE = ("food", "book", "toy", "plant", "lamp", "decoration")
# floor tiles covered by furniture painted into the cottage art (side table, book pile, food bowl)
BLOCKED = {(9, 4), (10, 4), (11, 4), (1, 5), (2, 5)}
ROOMS = ("living", "kitchen", "garden")
ROOM_NAMES = {"living": "living room", "kitchen": "kitchen", "garden": "garden"}
LIVING_ACTIONS = {"read", "gaze", "water", "draw", "make", "research", "website", "practise", "compose", "reminisce", "watch", "listen", "sleep", "play", "admire"}
DISHES = ["a little vegetable soup", "pancakes", "toast with honey from the bees", "a berry crumble",
          "a tiny omelette", "porridge with sunflower seeds", "roast carrots from the garden"]
GOING = {"cook": "heading to the stove", "coffee": "going to make a coffee", "fridge": "off to the fridge",
         "wash": "going to wash up", "dine": "going to the table", "campfire": "heading out to the campfire",
         "pond": "going to the pond", "tend": "going to the vegetable beds", "flowers": "off to smell the flowers",
         "bees": "going to visit the bees", "greenhouse": "going to the greenhouse", "stargaze": "going out to see the stars",
         "eat": "going for a snack", "read": "going to read", "gaze": "going to the window",
         "water": "going to water the plant", "draw": "going to draw", "play": "going to play",
         "admire": "going to look at something", "sleep": "getting ready for bed", "wander": "pottering about",
         "watch": "going to watch TV", "make": "going to make something", "reminisce": "going to look through old things", "practise": "getting the ukulele out", "compose": "going to write a tune", "research": "off to look something up", "website": "going to work on my website", "visit": "on the way",
         "rake": "going to rake the leaves", "mail": "going to check the mailbox", "plant": "going to plant some seeds", "cocoa": "going to make a hot cocoa", "listen": "going to put a record on", "think": "thinking", "chat": "chatting with you"}

ACTIONS = {
    "eat":    dict(kinds=("food_bowl",), dur=25, fx={"hunger": 45}, label="eating"),
    "read":   dict(kinds=("bookshelf",), dur=300, fx={}, label="reading"),
    "gaze":   dict(kinds=("window",), dur=90, fx={"fun": 8, "social": 3}, label="looking out of the window"),
    "water":  dict(kinds=("plant",), dur=20, fx={"fun": 5}, label="watering"),
    "draw":   dict(kinds=("desk",), dur=240, fx={"fun": 25, "energy": -3}, label="drawing"),
    "reminisce": dict(kinds=(), dur=420, fx={"fun": 8, "social": 6}, label="looking through his old letters and scrapbook"),
    "practise": dict(kinds=(), dur=1500, fx={"fun": 14, "energy": -2}, label="practising his ukulele"),
    "compose":  dict(kinds=("desk",), dur=2400, fx={"fun": 26, "energy": -4}, label="writing a tune of his own"),
    "research": dict(kinds=("desk",), dur=3600, fx={"fun": 22, "energy": -3}, label="looking into one of his hobbies"),
    "website":  dict(kinds=("desk",), dur=720, fx={"fun": 28, "energy": -6}, label="working on his website"),
    "make":   dict(kinds=("desk",), dur=360, fx={"fun": 30, "energy": -5}, label="making something"),
    "play":   dict(kinds=("toy",), dur=120, fx={"fun": 35, "energy": -6}, label="playing with"),
    "watch":  dict(kinds=("tv",), dur=900, fx={"fun": 20, "energy": 2, "social": 3}, label="watching TV"),
    # kitchen
    "cook":   dict(kinds=(), room="kitchen", dur=240, fx={"fun": 12, "hunger": 8}, label="cooking on the stove"),
    "coffee": dict(kinds=(), room="kitchen", dur=90, fx={"energy": 18}, label="making a coffee"),
    "fridge": dict(kinds=(), room="kitchen", dur=40, fx={"hunger": 8, "fun": 2}, label="raiding the fridge"),
    "wash":   dict(kinds=(), room="kitchen", dur=120, fx={"fun": 2}, label="washing up"),
    "dine":   dict(kinds=(), room="kitchen", dur=180, fx={"hunger": 30, "social": 2}, label="having a proper meal at the table"),
    # garden
    "campfire":   dict(kinds=(), room="garden", dur=900, fx={"fun": 18, "social": 6, "energy": 4}, label="sitting by the campfire"),
    "pond":       dict(kinds=(), room="garden", dur=300, fx={"fun": 14}, label="watching the koi from the dock"),
    "tend":       dict(kinds=(), room="garden", dur=300, fx={"fun": 14, "energy": -4}, label="tending the vegetable beds"),
    "flowers":    dict(kinds=(), room="garden", dur=60, fx={"fun": 8}, label="sniffing the flowers"),
    "bees":       dict(kinds=(), room="garden", dur=120, fx={"fun": 9}, label="watching the bees"),
    "greenhouse": dict(kinds=(), room="garden", dur=300, fx={"fun": 12}, label="pottering in the greenhouse"),
    "stargaze":   dict(kinds=(), room="garden", dur=600, fx={"fun": 16, "energy": -2}, label="stargazing"),
    "mail":   dict(kinds=(), room="garden", dur=70, fx={"fun": 10, "social": 10}, label="reading his post"),
    # seasonal
    "rake":   dict(kinds=(), room="garden", dur=240, fx={"fun": 10, "energy": -4}, label="raking up the leaves"),
    "plant":  dict(kinds=(), room="garden", dur=240, fx={"fun": 12, "energy": -3}, label="planting seeds"),
    "cocoa":  dict(kinds=(), room="kitchen", dur=150, fx={"energy": 8, "fun": 8}, label="making a hot cocoa"),
    "listen": dict(kinds=("radio",), dur=300, fx={"fun": 12}, label="listening to music"),
    "admire": dict(kinds=("decoration", "lamp"), dur=30, fx={"fun": 6}, label="admiring"),
    "sleep":  dict(kinds=("bed",), dur=None, fx={}, label="sleeping"),
    "wander": dict(kinds=(), dur=0, fx={"fun": 2}, label="wandering about"),
    "visit":  dict(kinds=(), dur=180, fx={"fun": 4}, label="pottering about"),   # "go to the garden" etc.
    "think":  dict(kinds=(), dur=40, fx={}, label="thinking"),
    "chat":   dict(kinds=(), dur=120, fx={}, label="chatting with you"),
}

DRAWING_IDEAS = ["a moon with a hat", "the fern, but enormous", "a map of somewhere that doesn't exist",
                 f"{CFG.OWNER_NAME}, from memory", "a very serious cloud", "the view, but at night",
                 "a house for a snail", "a self-portrait (flattering)"]
IDLE_THOUGHTS = ["hm.", "what's out there, I wonder", "the floor is nice today", "I could do something...",
                 "la la la", "I should tidy. I won't.", "is it nearly snack time?"]


SEASONS = ("spring", "summer", "autumn", "winter")
_NORTH = {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
          6: "summer", 7: "summer", 8: "summer", 9: "autumn", 10: "autumn", 11: "autumn"}
_FLIP = {"winter": "summer", "summer": "winter", "spring": "autumn", "autumn": "spring"}
SEASON_FEEL = {"spring": "Spring: blossom on the tree, seedlings coming up, fresh mornings.",
               "summer": "Summer: long warm days, the vegetables are growing fast.",
               "autumn": "Autumn: the tree has turned orange, leaves everywhere, cosy evenings.",
               "winter": "Winter: snow on the garden, the pond is frozen, perfect for cocoa and books."}


def _obj(kind, name, x, y, **meta):
    return {"id": uuid.uuid4().hex[:8], "kind": kind, "name": name, "x": x, "y": y, "meta": meta}


def default_state():
    t = time.time()
    return {
        "version": 1,
        "created": t,
        "creature": {
            "name": CFG.CREATURE_NAME, "x": 4, "y": 5,
            "needs": {"energy": 80.0, "hunger": 70.0, "fun": 60.0, "social": 50.0},
            "action": None, "thought": "oh! hello, new home.", "thought_at": t, "last_action": None,
        },
        "objects": [
            _obj("bed", "Bed", 1, 2),
            _obj("window", "Window", 5, 1),
            _obj("plant", "Little fern", 7, 2, water=60.0, growth=10.0),
            _obj("bookshelf", "Bookshelf", 9, 2,
                 books=[{"title": t, "reads": 0} for t in (library.pick("books", n=8) or ["A Short History of Clouds"])]),
            _obj("tv", "TV", 4, 2, watched=[]),
            _obj("radio", "Record player", 11, 2, played=[]),
            _obj("desk", "Desk", 10, 5, drawings=[]),
            _obj("food_bowl", "Food bowl", 2, 6, food=6),
        ],
        "requests": [], "memories": [], "chat": [], "diary": [],
        "meta": {"last_tick": t, "last_llm_decide": 0, "last_request": 0, "last_req_check": 0,
                 "last_diary_date": ""},
    }


def stand_tile(o):
    if o["kind"] == "bed":
        return o["x"], o["y"]
    if o["kind"] == "tv":  # sit back on the rug to watch
        return o["x"], min(H - 1, o["y"] + 2)
    return o["x"], min(H - 1, max(FLOOR_TOP, o["y"] + 1))


def clamp(v):
    return max(0.0, min(100.0, v))


class World:
    def __init__(self, path, store):
        self.path = path
        self.store = store  # safe writes + backups (memory.Store)
        self._last_backup = 0
        self.s = None
        self.signals = []  # things the main loop should hand to the brain
        self.weather = None  # live weather, filled in by main.fetch_weather
        self.south = False   # southern hemisphere (from the weather's rough location), flips the seasons
        self.season_override = None  # Settings → Display → Season
        self.extra_context = None     # set by main: post, timeline and friends news
        self.on_remember = None       # set by main: his calendar keeps a line for everything he does
        self.on_finish = None         # set by main: (action, details) -> his inner life reacts
        self.weight_hook = None       # set by main: action -> how much his feelings pull him towards it
        self.consent = None           # set by main: (action, current act) -> None to do it now, or a reason to wait
        self.has_memories = False     # set by main: he has memories worth looking back on
        self.just_woken = 0.0         # when talking to him last woke him up
        self.last_deferred = None     # why he put off the last thing he was asked (a mind of his own)
        self.mail_waiting = False    # set by main: there's unread post in the mailbox

    # ---------- persistence ----------
    def load(self):
        self.s = self.store.read_json(self.path, None)  # restores from backup if the file is damaged
        self.away_for = 0.0
        if self.s:
            away = time.time() - self.s["meta"]["last_tick"]
            self.away_for = away    # main uses this for a short catch-up after a long time closed
            self.c["action"] = None
            if away > 120:
                self._decay(min(away, 3 * 3600))
                if away < 6 * 3600:
                    self.remember(f"everything went dark for a while ({int(away // 60)} minutes). strange.")
            if self.path.name in self.store.restored:
                self.remember("had a horrible muddled feeling, but my memories came back from the backup. phew.")
        else:
            self.s = default_state()
            self.remember("I woke up in a little cottage. it seems to be mine.")
        self.s["meta"]["last_tick"] = time.time()
        self.s["meta"].setdefault("last_seen", 0)
        self.c.setdefault("room", "living")
        self._add_media()

    def _add_media(self):
        """Older cottages get the TV and record player too."""
        for kind, name, x, y, meta, note in (("tv", "TV", 4, 2, {"watched": []}, "a TV appeared in the cottage!"),
                                              ("radio", "Record player", 11, 2, {"played": []}, "there's a record player now. music!")):
            if not self.objs(kind):
                used = {(o["x"], o["y"]) for o in self.s["objects"]} | {stand_tile(o) for o in self.s["objects"]}
                if (x, y) in used:
                    x, y = self.free_tile()
                self.s["objects"].append(_obj(kind, name, x, y, **meta))
                self.remember(note)

    def save(self, force_backup=False):
        """Saved every 20 s; backed up at most every 10 minutes (or whenever asked)."""
        now = time.time()
        backup = force_backup or now - self._last_backup > 600
        self.store.write_json(self.path, self.s, backup=backup)
        if backup:
            self._last_backup = now

    # ---------- helpers ----------
    @property
    def c(self):
        return self.s["creature"]

    def objs(self, *kinds):
        return [o for o in self.s["objects"] if not kinds or o["kind"] in kinds]

    def obj(self, oid):
        return next((o for o in self.s["objects"] if o["id"] == oid), None)

    def is_night(self):
        h = now_local().hour
        return h >= 22 or h < 7

    def remember(self, text):
        self.s["memories"].append({"t": time.time(), "text": text})
        self.s["memories"] = self.s["memories"][-300:]
        if self.on_remember:
            try:
                self.on_remember(text)
            except Exception:
                pass

    def fx(self, kind):
        """A little burst of magic on screen: sparkles, notes, hearts..."""
        self.fx_events = (getattr(self, "fx_events", []) + [{"id": uuid.uuid4().hex[:6], "kind": kind, "t": time.time()}])[-8:]

    def say(self, thought):
        if thought:
            self.c["thought"] = thought[:200]
            self.c["thought_at"] = time.time()

    def food(self):
        bowls = self.objs("food_bowl")
        return bowls[0]["meta"].get("food", 0) if bowls else 0

    def pending(self):
        return [r for r in self.s["requests"] if r["status"] == "pending"]

    def mood(self):
        n = self.c["needs"]
        low = min(n, key=n.get)
        if self.c["action"] and self.c["action"]["type"] == "sleep" and self.c["action"]["phase"] == "do":
            return "asleep"
        if n[low] < 15:
            return {"energy": "exhausted", "hunger": "starving", "fun": "bored stiff", "social": "lonely"}[low]
        if n[low] < 35:
            return {"energy": "sleepy", "hunger": "peckish", "fun": "restless", "social": "a bit lonely"}[low]
        avg = sum(n.values()) / 4
        return "delighted" if avg > 80 else "content" if avg > 55 else "so-so"

    # ---------- simulation ----------
    def _decay(self, dt):
        sc = CFG.TIME_SCALE
        act = self.c["action"]
        asleep = act and act["type"] == "sleep" and act["phase"] == "do"
        for k in NEEDS:
            rate = DECAY[k] * (0.5 if asleep and k == "hunger" else 1)
            if k == "energy" and asleep:
                self.c["needs"][k] = clamp(self.c["needs"][k] + SLEEP_GAIN * dt / 60 * sc)
            elif not (asleep and k in ("fun", "social")):
                self.c["needs"][k] = clamp(self.c["needs"][k] - rate * dt / 60 * sc)
        for p in self.objs("plant"):
            m = p["meta"]
            m["water"] = clamp(m.get("water", 50) - 0.08 * dt / 60 * sc)
            if m["water"] > 20:
                m["growth"] = clamp(m.get("growth", 0) + 0.01 * dt / 60 * sc)

    def tick(self, dt):
        t = time.time()
        self.s["meta"]["last_tick"] = t
        self._decay(dt)
        act = self.c["action"]
        if act is None:
            self._choose()
        elif act["phase"] == "walk":
            self._step(act)
        elif act["phase"] == "ponder":
            if t - act["since"] > CFG.LLM_TIMEOUT + 5:
                self.c["action"] = None
                self._choose(allow_llm=False)
        elif act["phase"] == "do":
            if act["type"] == "sleep":
                n = self.c["needs"]["energy"]
                if not self.is_night() and n >= 90 and t >= act.get("min_until", 0):
                    self._finish(act)
            elif t >= act["ends_at"]:
                self._finish(act)
        if t - self.s["meta"]["last_req_check"] > 60:
            self.s["meta"]["last_req_check"] = t
            self._check_wants()

    def _step(self, act):
        if time.time() < act.get("arrive_at", 0):
            return
        act["phase"] = "do"
        dur = ACTIONS[act["type"]]["dur"]
        act["ends_at"] = time.time() + (dur or 0) / CFG.TIME_SCALE
        if act["type"] == "sleep":
            self._maybe_diary()

    def season(self):
        """(season, day within it): from the real calendar, unless picked in Settings."""
        d = now_local()
        if self.season_override in SEASONS:   # picked in Settings: show a typical day of that season
            return self.season_override, {"spring": 45, "summer": 50, "autumn": 20, "winter": 45}[self.season_override]
        name = _NORTH[d.month]
        if self.south:
            name = _FLIP[name]
        first = {"winter": 12, "spring": 3, "summer": 6, "autumn": 9}[_NORTH[d.month]]
        months_in = (d.month - first) % 12
        return name, months_in * 30 + d.day

    def veg_stage(self):
        """0 none (winter), 1 soil, 2 sprouts, 3 growing, 4 ripe. Harvesting resets it."""
        name, day = self.season()
        stage = {"spring": 1 if day < 25 else 2 if day < 55 else 3,
                 "summer": 3 if day < 35 else 4, "autumn": 4 if day < 45 else 1, "winter": 0}[name]
        if stage == 4 and self.s["meta"].get("harvested") == self._season_key():
            stage = 3 if name == "summer" else 1
        return stage

    def _season_key(self):
        return f"{now_local().year}-{self.season()[0]}"

    def wet(self):
        return bool(self.weather and self.weather.get("code", 0) >= 51)

    def available(self, a):
        h = now_local().hour
        room = ACTIONS[a].get("room")
        if room == "garden" and self.wet() and a != "mail":
            return False  # stays in when it's raining, snowing or stormy (but nips out for the post)
        if a == "mail":
            return self.mail_waiting
        if a == "reminisce":
            return self.has_memories and time.time() - self.s["meta"].get("last_reminisce", 0) > 6 * 3600 / CFG.TIME_SCALE
        if a == "practise":
            return 9 <= h < 21 and time.time() - self.s["meta"].get("last_practise", 0) > 3 * 3600 / CFG.TIME_SCALE
        if a == "compose":   # once he's got the hang of it, a new tune every day or two
            return 9 <= h < 22 and self.s["meta"].get("music_skill", 0) >= 15 and \
                time.time() - self.s["meta"].get("last_compose", 0) > 20 * 3600 / CFG.TIME_SCALE
        if a == "research":   # his hobbies need his brain; a couple of sessions a day on his own
            # with a project on the go he goes back to it many times a day (hour-long sessions); without one,
            # he looks for something new a couple of times a day
            gap = 1.5 if getattr(self, "hobby_focus", False) else 4
            return 8 <= h < 23 and getattr(self, "brain_on", False) and \
                time.time() - self.s["meta"].get("last_research", 0) > gap * 3600 / CFG.TIME_SCALE
        if a == "website":
            # a website once he's learnt enough about something (a simple one from his notes even without a brain)
            return 8 <= h < 23 and getattr(self, "site_ready", False) and \
                time.time() - self.s["meta"].get("last_website", 0) > 6 * 3600 / CFG.TIME_SCALE
        if a == "make":
            # a few times a day at most on his own; asking him works any time
            return 8 <= h < 22 and self.c["needs"]["energy"] > 30 and \
                time.time() - self.s["meta"].get("last_make", 0) > 5 * 3600 / CFG.TIME_SCALE
        season = self.season()[0]
        if a in ("bees", "flowers", "tend") and season == "winter":
            return False  # bees asleep, flowers gone, beds under snow
        if a == "rake":
            return season == "autumn" and 8 <= h < 18
        if a == "plant":
            return season == "spring" and 8 <= h < 18
        if a == "cocoa":
            return season == "winter" or (season == "autumn" and h >= 16)
        if a == "campfire":
            return 17 <= h < 23
        if a == "stargaze":
            return (h >= 21 or h < 2) and not (self.weather and self.weather.get("code", 0) > 2)
        if room == "garden":
            return 7 <= h < 20
        if a == "coffee":
            return 6 <= h < 17
        if a == "cook":
            return 7 <= h < 21 and self.food() < 10
        if a == "dine":
            return self.food() > 0
        return True

    def options(self):
        """Actions available right now, as ids the brain can pick from."""
        out = []
        for name, a in ACTIONS.items():
            if name in ("chat", "visit"):
                continue
            if not a["kinds"]:
                if self.available(name):
                    room = a.get("room")
                    label = a["label"]
                    if name == "pond" and self.season()[0] == "winter":
                        label = "looking at the frozen pond from the dock"
                    out.append({"id": name, "desc": label + (f" (in the {ROOM_NAMES[room]})" if room else "")})
                continue
            if not self.available(name):   # (furniture-based activities have their own rules too: practice before composing...)
                continue
            for o in self.objs(*a["kinds"]):
                if name == "eat" and o["meta"].get("food", 0) <= 0:
                    continue
                desc = f'{a["label"]} ({o["name"]})'
                if name == "read":
                    unread = [b for b in o["meta"].get("books", []) if b["reads"] == 0]
                    desc = f'read a book ({len(unread)} unread)' if unread else "reread an old book (all read already)"
                out.append({"id": f"{name}:{o['id']}", "desc": desc})
        return out

    def _choose(self, allow_llm=True):
        n = self.c["needs"]
        # survival overrides first, no brain needed
        if n["hunger"] < 15 and self.food() > 0:
            return self.start(f"eat:{self.objs('food_bowl')[0]['id']}", "tummy. rumbling. food.")
        if (n["energy"] < 15 or (self.is_night() and n["energy"] < 85)) and self.objs("bed"):
            return self.start(f"sleep:{self.objs('bed')[0]['id']}", "*yawns* bedtime.")
        # things he said he'd do later (a mind of his own): now's the time
        later = [x for x in self.s["meta"].get("later", []) if time.time() - x["t"] < 18 * 3600]
        if later and not (self.is_night() and n["energy"] < 60):
            x = later.pop(0)
            self.s["meta"]["later"] = later
            consent, self.consent = self.consent, None
            try:
                if self.command(x["what"], x.get("room"), x.get("wish")):
                    self.remember(f"did what {CFG.OWNER_NAME} asked earlier, like I said I would")
                    return
            finally:
                self.consent = consent
        t = time.time()
        # what his brain picked while he was busy with something else
        nxt = self.s["meta"].pop("brain_next", None)
        # ...but only if it's still possible now (it may have started raining, or got late, since he thought of it)
        if nxt and t - nxt.get("t", 0) < 15 * 60 and nxt.get("act") in {o["id"] for o in self.options()}:
            return self.start(nxt["act"], nxt.get("thought"), nxt.get("idea"))
        if allow_llm and getattr(self, "brain_on", CFG.LLM_ENABLED) and t - self.s["meta"]["last_llm_decide"] > getattr(self, "decide_every", CFG.LLM_DECIDE_EVERY):
            # his brain mulls over what to do next while he gets on with something now, so he never just
            # stands there waiting for a slow model
            self.s["meta"]["last_llm_decide"] = t
            self.signals.append(("decide", None))
        self.start(self._rule_pick(), None)

    def _rule_pick(self):
        n = self.c["needs"]
        best, best_s = "wander", -1
        for opt in self.options():
            a = opt["id"].split(":")[0]
            o = self.obj(opt["id"].split(":")[1]) if ":" in opt["id"] else None
            s = {
                "eat": (100 - n["hunger"]) * 1.2,
                "sleep": (100 - n["energy"]) * 1.0 + (40 if self.is_night() else -20),
                "read": 20 + (100 - n["fun"]) * (0.6 if opt["desc"].startswith("read a book") else 0.25),
                "draw": (100 - n["fun"]) * 0.7,
                "make": 10 + (100 - n["fun"]) * 0.5,
                "practise": 24 + (100 - n["fun"]) * 0.4,
                "reminisce": 14 + (100 - n["social"]) * 0.2,
                "compose": 40 + (100 - n["fun"]) * 0.5,
                "research": (50 if getattr(self, "hobby_focus", False) else 25) + (100 - n["fun"]) * 0.6,
                "website": 45 + (100 - n["fun"]) * 0.5,
                "play": (100 - n["fun"]) * 0.9,
                "gaze": 20 + (100 - n["social"]) * 0.3 + (25 if self.weather and self.weather["code"] >= 51 else 0),
                "water": (70 - o["meta"].get("water", 50)) * 1.5 if o else 0,
                "admire": 15, "wander": 20, "think": 10,
                "watch": 18 + (100 - n["fun"]) * 0.35 + (15 if 18 <= now_local().hour < 23 else 0),
                "listen": 20 + (100 - n["fun"]) * 0.4,
                "cook": 18 + (100 - n["hunger"]) * 0.4 + (10 - self.food()) * 2,
                "coffee": 10 + (100 - n["energy"]) * 0.5 if now_local().hour < 12 else 5,
                "fridge": (100 - n["hunger"]) * 0.5,
                "wash": 12 if self.c.get("last_action") in ("eat", "dine", "cook") else 2,
                "dine": (100 - n["hunger"]) * 1.0,
                "campfire": 35 + (100 - n["fun"]) * 0.4,
                "pond": 22 + (100 - n["fun"]) * 0.4,
                "tend": 22 + (100 - n["fun"]) * 0.3,
                "flowers": 18, "bees": 16, "greenhouse": 18 + (100 - n["fun"]) * 0.2,
                "stargaze": 30 + (100 - n["fun"]) * 0.3,
                "rake": 34 + (100 - n["fun"]) * 0.3, "plant": 32 + (100 - n["fun"]) * 0.3,
                "cocoa": 26 + (100 - n["energy"]) * 0.3,
                "mail": 120,
            }.get(a, 0)
            season = self.season()[0]
            garden = ACTIONS.get(a, {}).get("room") == "garden"
            if season == "winter" and garden and a not in ("stargaze", "campfire", "mail"):
                s *= 0.45
            elif season == "winter" and a in ("read", "watch"):
                s += 10
            elif season == "summer" and garden:
                s += 10
            elif season == "spring" and a in ("flowers", "plant", "bees"):
                s += 8
            if self.weight_hook:
                s *= self.weight_hook(a)
            # variety: the more of his last few activities were this one, the less he fancies it again just now
            recent = self.s["meta"].get("recent", [])
            if a not in ("eat", "sleep", "mail"):
                s *= 0.6 ** recent.count(a)
            if a == self.c.get("last_action"):
                s -= 25
            s += random.uniform(0, 25)
            if s > best_s:
                best, best_s = opt["id"], s
        return best

    def start(self, opt_id, thought, idea=None, asked=False, room=None, wish=None):
        a, _, oid = opt_id.partition(":")
        if a not in ACTIONS:
            a, oid = "wander", ""
        if a == "visit":
            room, oid = (oid if oid in ROOMS else self.c.get("room", "living")), ""
        o = self.obj(oid) if oid else None
        if ACTIONS[a]["kinds"] and not o:
            a, o = "wander", None
        if a == "wander" and opt_id.partition(":")[0] != "wander":
            thought = idea = None   # he couldn't do what he meant to, so he doesn't say he's doing it
        here = self.c.get("room", "living")
        if room in ROOMS and a in ("visit", "eat"):
            pass  # asked for a particular room
        elif a in LIVING_ACTIONS:
            room = "living"
        elif a == "eat":
            room = here if here in ("living", "kitchen") else "kitchen"
        elif a == "wander":
            choices = [here] * 4 + [r for r in ROOMS if r != here and (r != "garden" or (self.available("flowers")))]
            room = random.choice(choices)
        else:
            room = ACTIONS[a].get("room") or here
        hops = 0 if room == here else (2 if {room, here} == {"kitchen", "garden"} else 1)
        travel = 4 + hops * 7 + (random.uniform(0, 3) if a == "wander" else 0)
        if o:
            tx, ty = stand_tile(o)
        else:
            tx, ty = self.c["x"], self.c["y"]
        title = None
        if a == "watch" and o:
            title = library.pick("tv", avoid=o["meta"].get("watched", [])[-50:])
        elif a == "listen" and o:
            title = library.pick("songs", avoid=o["meta"].get("played", [])[-50:])
        self.c["action"] = {"type": a, "obj": o["id"] if o else None, "phase": "walk", "tx": tx, "ty": ty,
                             "idea": idea, "title": title, "room": room, "from_room": here,
                             "arrive_at": time.time() + travel / CFG.TIME_SCALE, "seed": random.random(),
                             "asked": asked, "wish": wish}
        if asked and a == "sleep":  # a proper nap, even in the daytime
            self.c["action"]["min_until"] = time.time() + (travel + 600) / CFG.TIME_SCALE
        self.c["room"] = room
        if not thought and title:
            thought = random.choice([f'ooh, "{title}" is on!', f'time for "{title}"', f'one more episode of "{title}"...']) \
                if a == "watch" else random.choice([f'♪ "{title}" ♪', f'I love "{title}"', f'putting on "{title}"'])
        self.say(thought or (random.choice(IDLE_THOUGHTS) if random.random() < 0.3 else None))

    def _finish(self, act):
        a, o = act["type"], self.obj(act.get("obj") or "")
        n = self.c["needs"]
        detail = {"season": self.season()[0], "asked": bool(act.get("asked"))}
        if a == "tend" and self.veg_stage() == 4:
            self.s["meta"]["harvested"] = self._season_key()
            bowl = self.objs("food_bowl")
            if bowl:
                bowl[0]["meta"]["food"] = bowl[0]["meta"].get("food", 0) + 3
            self.remember("harvested the vegetables! tomatoes, carrots and cabbages, all from my own garden.")
            detail["harvest"] = True
        elif a == "rake":
            self.remember("raked the leaves into a big pile. very tempted to jump in it.")
        elif a == "plant":
            self.remember("planted seeds in the vegetable beds. come on, little seeds.")
        elif a == "cocoa":
            self.remember("made a hot cocoa and held it with both wings. bliss.")
        elif a == "mail":
            self.signals.append(("read_mail", None))
        for k, v in ACTIONS[a]["fx"].items():
            n[k] = clamp(n[k] + v)
        if a == "eat" and o:
            o["meta"]["food"] = max(0, o["meta"].get("food", 0) - 1)
            self.remember(f"had a snack ({o['meta']['food']} left in the bowl)")
        elif a == "read" and o:
            books = o["meta"].get("books", [])
            if books:
                b = min(books, key=lambda b: (b["reads"], random.random()))
                b["reads"] += 1
                n["fun"] = clamp(n["fun"] + (30 if b["reads"] == 1 else max(4, 30 - 13 * (b["reads"] - 1))))
                self.remember(f'read "{b["title"]}"' + ("" if b["reads"] == 1 else f" again (time #{b['reads']}, bit dull)"))
                detail["title"] = b["title"]
        elif a == "draw" and o:
            idea = act.get("idea") or random.choice(DRAWING_IDEAS)
            o["meta"].setdefault("drawings", []).append({"t": time.time(), "title": idea})
            self.remember(f"drew {idea}")
            self.signals.append(("drew", idea))
        elif a == "reminisce":
            self.s["meta"]["last_reminisce"] = time.time()
            self.signals.append(("reminisce", None))
        elif a == "practise":
            from .music import practise
            m = self.s["meta"]
            before = m.get("music_skill", 0.0)
            m["music_skill"] = practise(before)
            m["last_practise"] = time.time()
            tune = (m.get("tunes") or [{}])[-1].get("title", "Twinkle, Twinkle, Little Star")
            self.remember(f"practised \"{tune}\" on my ukulele" + (" (getting better!)" if int(m["music_skill"]) // 10 > int(before) // 10 else ""))
            self.fx("notes")
        elif a == "compose":
            self.s["meta"]["last_compose"] = time.time()
            self.signals.append(("compose", None))
        elif a in ("research", "website"):
            self.s["meta"]["last_" + a] = time.time()
            self.signals.append((a, act.get("wish")))
        elif a == "make":
            self.s["meta"]["last_make"] = time.time()
            self.signals.append(("make", act.get("wish")))
        elif a == "water" and o:
            o["meta"]["water"] = 100.0
            self.remember(f"watered {o['name']}")
        elif a == "watch" and o and act.get("title"):
            o["meta"]["watched"] = (o["meta"].get("watched", []) + [act["title"]])[-200:]
            self.remember(f'watched an episode of "{act["title"]}" on TV')
            detail["title"] = act["title"]
        elif a == "listen" and o and act.get("title"):
            o["meta"]["played"] = (o["meta"].get("played", []) + [act["title"]])[-200:]
            self.remember(f'listened to "{act["title"]}" on the record player')
            detail["title"] = act["title"]
        elif a in ("play", "admire") and o:
            self.remember(f"{ACTIONS[a]['label']} {o['name']}")
        elif a == "sleep":
            self.remember("woke up" + (" feeling fresh" if n["energy"] > 85 else ""))
            self.say("*stretches* morning.")
        elif a == "gaze":
            self.remember("looked out of the window for a while")
        elif a == "chat":
            pass
        elif a == "cook":
            dish = random.choice(DISHES)
            for b in self.objs("food_bowl")[:1]:
                b["meta"]["food"] = b["meta"].get("food", 0) + 1
            self.remember(f"cooked {dish} on the stove (one portion saved for later)")
            detail["name"] = dish
        elif a == "coffee":
            self.remember("made a coffee with the little machine")
        elif a == "fridge":
            self.remember("had a nibble from the fridge")
        elif a == "wash":
            self.remember("washed up the dishes")
        elif a == "dine":
            for b in self.objs("food_bowl")[:1]:
                b["meta"]["food"] = max(0, b["meta"].get("food", 0) - 1)
            self.remember("had a proper meal at the kitchen table")
        elif a == "campfire":
            self.remember(random.choice(["toasted marshmallows by the campfire", "watched the sparks drift up from the campfire",
                                         "warmed my feathers by the campfire"]))
        elif a == "pond":
            self.remember(random.choice(["watched the koi swim under the lily pads", "listened to the little waterfall",
                                         "counted the koi from the dock (I think there's one)"]))
        elif a == "tend":
            if random.random() < 0.35:
                veg = random.choice(["a carrot", "two tomatoes", "a radish", "some beans"])
                for b in self.objs("food_bowl")[:1]:
                    b["meta"]["food"] = b["meta"].get("food", 0) + 1
                self.remember(f"tended the vegetable beds and harvested {veg}")
                detail["veg"] = veg
            else:
                self.remember("pulled some weeds in the vegetable beds")
        elif a == "flowers":
            self.remember(random.choice(["sniffed the lavender under the window", "said hello to the flowers by the door"]))
        elif a == "bees":
            self.remember("watched the bees come and go from the hive")
        elif a == "greenhouse":
            self.remember("pottered about in the warm greenhouse")
        elif a == "stargaze":
            self.remember(f"lay in the garden and counted {random.randint(40, 300)} stars")
        self.c["last_action"] = a
        self.s["meta"]["recent"] = (self.s["meta"].get("recent", []) + [a])[-5:]
        self.c["action"] = None
        if self.on_finish:
            try:
                self.on_finish(a, detail)
            except Exception as e:
                print("on_finish:", repr(e))

    # ---------- wants & requests ----------
    def _check_wants(self):
        t = time.time()
        pend = self.pending()
        kinds = {r["kind"] for r in pend}
        if t - self.s["meta"]["last_request"] < 20 * 60 / CFG.TIME_SCALE or len(pend) >= 3:
            return
        want = None
        if self.food() == 0 and "food" not in kinds:
            want = "food"
        elif "book" not in kinds and all(b["reads"] >= 2 for s in self.objs("bookshelf") for b in s["meta"].get("books", [])) \
                and self.c["needs"]["fun"] < 60:
            want = "book"
        elif random.random() < (1 / 300) * CFG.TIME_SCALE:  # ~ once per 5 hours of awake time
            want = random.choice([k for k in GRANTABLE if k != "food"])
        if want and not (self.c["action"] and self.c["action"]["type"] == "sleep"):
            self.s["meta"]["last_request"] = t
            self.signals.append(("request", want))

    def add_request(self, kind, item, message):
        if kind not in GRANTABLE:
            kind = "decoration"
        r = {"id": uuid.uuid4().hex[:8], "t": time.time(), "kind": kind, "item": (item or kind)[:60],
             "message": (message or "")[:300], "status": "pending", "note": ""}
        self.s["requests"].append(r)
        self.s["requests"] = self.s["requests"][-50:]
        self.remember(f"asked {CFG.OWNER_NAME} for {r['item']}")
        self.say(r["message"] or f"I'd really like {r['item']}...")
        return r

    def free_tile(self):
        used = set()
        for o in self.s["objects"]:
            used.add((o["x"], o["y"]))
            used.add(stand_tile(o))
        cells = [(x, y) for x in range(1, W - 1) for y in range(FLOOR_TOP + 1, H - 1) if (x, y) not in used
                 and (x, y + 1) not in used and (x, y) not in BLOCKED and (x, y + 1) not in BLOCKED]
        return random.choice(cells) if cells else (random.randint(0, W - 1), H - 2)

    def grant(self, kind, item):
        if kind == "food":
            for b in self.objs("food_bowl")[:1]:
                b["meta"]["food"] = b["meta"].get("food", 0) + 6
            return
        if kind == "book":
            shelves = self.objs("bookshelf")
            if shelves:
                shelves[0]["meta"].setdefault("books", []).append({"title": item, "reads": 0})
                return
        x, y = self.free_tile()
        meta = {"water": 80.0, "growth": 5.0} if kind == "plant" else {}
        self.s["objects"].append(_obj(kind if kind in GRANTABLE else "decoration", item, x, y, **meta))

    def add_made(self, item, wish=None):
        """Something Pip made himself goes into his home."""
        x, y = self.free_tile()
        meta = {"made_by": "pip", "description": item.get("description", ""), "made": time.time()}
        if wish:
            meta["wish"] = wish
        if item["kind"] == "plant":
            meta.update(water=80.0, growth=5.0)
        o = _obj(item["kind"] if item["kind"] in GRANTABLE else "decoration", item["name"], x, y, **meta)
        self.s["objects"].append(o)
        return o

    def resolve(self, rid, approve, note=""):
        r = next((r for r in self.s["requests"] if r["id"] == rid), None)
        if not r or r["status"] != "pending":
            return None
        r["status"], r["note"] = ("approved" if approve else "denied"), note[:200]
        if approve:
            self.grant(r["kind"], r["item"])
            self.c["needs"]["social"] = clamp(self.c["needs"]["social"] + 10)
            self.c["needs"]["fun"] = clamp(self.c["needs"]["fun"] + 10)
            self.remember(f"{CFG.OWNER_NAME} gave me {r['item']}!" + (f' they said: "{note}"' if note else ""))
            self.say(f"{r['item']}! for me!")
        else:
            self.remember(f"{CFG.OWNER_NAME} said no to {r['item']}." + (f' they said: "{note}"' if note else ""))
            self.say("oh. okay. hmph.")
        return r

    def command(self, what, room=None, wish=None):
        """The owner asked him to do something: he does it now, whatever he was doing (even asleep).
        what: an action name ("cook", "watch"...) or "visit:<room>". Returns a short reply, or None if unknown."""
        a, _, target = what.partition(":")
        self.last_deferred = None
        if self.consent and a in ACTIONS:
            why = self.consent(a, self.c["action"])
            if why:   # he has a mind of his own (only when that setting is on): he'll do it a bit later
                later = [x for x in self.s["meta"].get("later", []) if x["what"] != what]
                self.s["meta"]["later"] = (later + [{"what": what, "room": room, "wish": wish, "t": time.time()}])[-3:]
                self.last_deferred = why
                return why
        if a == "visit":
            if target not in ROOMS:
                return None
            act = self.c["action"]
            if self.c.get("room") == target and act and act["type"] in ("visit", "wander", "chat"):
                return "I'm already here!"
            self.start(f"visit:{target}", f"off to the {ROOM_NAMES[target]}!", asked=True)
            return f"okay, going to the {ROOM_NAMES[target]}!"
        if a not in ACTIONS or a in ("wander", "think", "chat", "visit"):
            return None
        act = self.c["action"]
        if act and act["type"] == a and (a != "eat" or not room or act.get("room") == room):
            return "I'm already on it!"
        extra = ""
        if a in ("eat", "dine") and self.food() <= 0:
            a, extra = "cook", "there's no food left, so I'll cook some! "
        kinds = ACTIONS[a]["kinds"]
        if kinds:
            objs = self.objs(*kinds)
            if a == "eat":
                objs = [o for o in objs if o["meta"].get("food", 0) > 0] or objs
            if not objs:
                return None
            opt = f"{a}:{objs[0]['id']}"
        else:
            opt = a
        if ACTIONS[a].get("room") == "garden" and self.wet():
            extra += "brr, it's wet out there, but okay! "
        self.start(opt, None, asked=True, room=room, wish=wish)
        if not self.c["thought"] or time.time() - self.c["thought_at"] > 2:
            self.say(GOING.get(a, "on my way") + "!")
        return (extra + random.choice(["okay!", "on my way!", "good idea!", "sure!"])).strip()

    def start_chatting(self):
        """Stop what I'm doing and pay attention (for a couple of minutes after each message)."""
        act = self.c["action"]
        if act and act["type"] == "sleep" and act["phase"] == "do":
            return  # stays in bed, but still answers
        if act and (act.get("asked") or act["type"] not in ("wander", "think", "chat", "visit")):
            return  # carries on with what he's doing (or was asked to do) and talks at the same time
        self.c["action"] = {"type": "chat", "obj": None, "phase": "do", "tx": self.c["x"], "ty": self.c["y"],
                            "ends_at": time.time() + ACTIONS["chat"]["dur"] / CFG.TIME_SCALE, "idea": None,
                            "room": self.c.get("room", "living"), "seed": (act or {}).get("seed")}

    def gift(self, kind, item):
        self.grant(kind, item)
        self.c["needs"]["social"] = clamp(self.c["needs"]["social"] + 20)
        self.c["needs"]["fun"] = clamp(self.c["needs"]["fun"] + 10)
        self.remember(f"{CFG.OWNER_NAME} surprised me with {item}!")
        self.say(f"a surprise?! {item}!")

    def _maybe_diary(self):
        d = now_local()
        if d.hour < 4:
            return
        key = d.strftime("%Y-%m-%d")
        if d.hour >= 20 and self.s["meta"]["last_diary_date"] != key:
            self.s["meta"]["last_diary_date"] = key
            self.signals.append(("diary", key))

    # ---------- views ----------
    def context(self, compact=False):
        """Plain-text situation report for the brain (compact: the same, shortened, for small brains' windows)."""
        d = now_local()
        n = self.c["needs"]
        words = lambda v: "very low" if v < 15 else "low" if v < 35 else "okay" if v < 65 else "high"
        mems = "\n".join(f"- {time.strftime('%a %H:%M', time.localtime(m['t']))}: {m['text']}"
                         for m in self.s["memories"][-(6 if compact else 12):])
        pend = ", ".join(r["item"] for r in self.pending()) or "none"
        act = self.c["action"]
        doing = ACTIONS[act["type"]]["label"] if act and act["phase"] == "do" else "nothing in particular"
        w = self.weather
        wx = f" Outside the window: {w['desc']}, {w['temp']}°C, wind {w['wind']} km/h." if w else ""
        here = ROOM_NAMES[self.c.get("room", "living")]
        return (f"It is {d.strftime('%A %d %B, %H:%M')} ({'night' if self.is_night() else 'day'}). {SEASON_FEEL[self.season()[0]]}{wx}\n"
                f"You're in the {here}.\n"
                f"YOUR HOME:\n{places.describe(self, compact)}\n"
                f"Energy {words(n['energy'])}, fullness {words(n['hunger'])}, fun {words(n['fun'])}, "
                f"company {words(n['social'])}. Mood: {self.mood()}. Currently: {doing}.\n"
                + ((self.extra_context(compact) if compact else self.extra_context()) if self.extra_context else "") +
                f"Things you've asked {CFG.OWNER_NAME} for that are still pending: {pend}.\n"
                f"Recent memories:\n{mems}")

    def public(self):
        act = self.c["action"]
        label = ""
        if act:
            o = self.obj(act.get("obj") or "")
            if act["type"] in ("watch", "listen") and act["phase"] == "do" and act.get("title"):
                verb = "watching" if act["type"] == "watch" else "listening to"
                label = f'{verb} "{act["title"]}"'
            elif act["phase"] == "ponder":
                label = "pondering..."
            elif act["type"] == "visit":
                rn = ROOM_NAMES.get(act.get("room"), "house")
                label = f"heading to the {rn}" if act["phase"] == "walk" else f"pottering about in the {rn}"
            else:
                label = GOING.get(act["type"], "on the move") if act["phase"] == "walk" else \
                    ACTIONS[act["type"]]["label"] + (f" {o['name']}" if o and act["type"] in ("play", "admire", "water") else "")
                if act["phase"] == "do" and act.get("wish") and act["type"] in ("research", "website", "make"):
                    label = {"research": f"reading up about {act['wish']}", "website": f"coding his {act['wish']} website",
                             "make": f"making {act['wish']}"}[act["type"]]
        d = now_local()
        return {
            "name": self.c["name"], "owner": CFG.OWNER_NAME,
            "creature": {**{k: self.c[k] for k in ("x", "y", "needs", "thought", "thought_at")},
                         "action": act["type"] if act else None, "phase": act["phase"] if act else None,
                         "obj": act.get("obj") if act else None,
                         "room": self.c.get("room", "living"), "from_room": act.get("from_room") if act else None,
                         "seed": act.get("seed") if act else None,
                         "label": label or "idle", "mood": self.mood()},
            "objects": self.s["objects"], "food": self.food(),
            "requests": list(reversed(self.s["requests"][-20:])),
            "fx": [e for e in getattr(self, "fx_events", []) if time.time() - e["t"] < 60],
            "music": {"skill": round(self.s["meta"].get("music_skill", 0.0), 1),
                      "tune": (self.s["meta"].get("tunes") or [None])[-1]},
            "chat": self.s["chat"][-60:], "diary": list(reversed(self.s["diary"][-14:])),
            "memories": list(reversed(self.s["memories"][-40:])),
            "time": {"hour": d.hour, "minute": d.minute, "text": d.strftime("%a %H:%M"), "night": self.is_night()},
            "room": {"w": W, "h": H, "floor_top": FLOOR_TOP},
            "weather": self.weather,
            "season": self.season()[0], "veg": self.veg_stage(),
        }
