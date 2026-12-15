"""Threads: the things on Pip's mind. Goals he works towards across days, a few at a time.

A thread is a plain record kept in inner.json (so save slots keep it): what it is, why he cares, a few steps
("tend the beds x4"), and links (a hobby, a friend, a thing he made). Threads start from things that really
happen in his life (a new season, something he made, a hobby that takes hold), using plain rules, so they work
without any brain. The brain never creates, finishes or changes them.

They don't force anything. An active thread makes the actions that move it forward a bit more appealing
(see pull()), and when an action finishes, the matching step goes up. Eating and sleeping still come first,
and he still likes variety.

The brain's only part: when the word rules can't tell what you meant, it may pick one of his real activities.

Kinds: garden (one per season), make (a better version of something he made), hobby (his big project,
linked from hobbies.py, never copied) and owner (something you gave him to think about; see give()).
Letter threads come later.
"""
import random
import re
import time
import uuid

from . import intent

MAX_ACTIVE = 5
PAUSE_AFTER = 7 * 86400      # no progress for a week: he puts it to one side
DROP_AFTER = 30 * 86400      # put aside for a month: he quietly lets it go
KEEP_DONE = 30
PULL_OWN, PULL_OWNER = 1.5, 1.8
MAKE_CHANCE = 1 / 3

GARDEN = {   # what looking after the garden means in each season (growing follows the calendar, not tending)
    "spring": ("get the vegetable beds going this spring", "the beds are bare and it's time to sow",
               [("plant", 2), ("tend", 2)]),
    "summer": ("look after the vegetable beds this summer", "everything's growing and needs a bit of care",
               [("tend", 4)]),
    "autumn": ("get the garden ready for autumn", "the leaves are coming down and the last veg needs picking",
               [("rake", 2), ("tend", 1)]),
    "winter": ("keep the greenhouse going through the winter", "it's the only green, growing place until spring",
               [("greenhouse", 3)]),
}


# ---------- understanding what the owner gives him ----------
# words for things he can do that intent.py doesn't list (it's about "do this now", not "get into this")
EXTRA = [("practise", r"ukulele|\binstrument|\bpracti[sc]e (my |the |your |his )?(music|playing)"),
         ("compose", r"\bcompos|\bwrite (a |some |your own |more )?(song|tune|music)|\b(songs?|tunes?) of (your|his) own"),
         ("research", r"\bresearch\b")]
OWNER_STEPS = 3                 # "learn to bake" = cook three times
SEASON_ONLY = {"rake": ("autumn",), "plant": ("spring",), "tend": ("spring", "summer", "autumn"),
               "bees": ("spring", "summer", "autumn"), "flowers": ("spring", "summer", "autumn")}
NOT_GOALS = {"sleep", "eat", "fridge", "wash", "wander", "think", "chat", "visit", "mail"}


def understand(text, name=""):
    """What the owner's words could mean in his life: {"kind": "hobby", "topic"} | {"kind": "make", "wish"} |
    {"kind": "action", "action"} | None. Plain word rules (the same ones chat uses), no brain."""
    topic = intent.learn_wish(text, name)
    if topic:
        return {"kind": "hobby", "topic": topic}
    wish = intent.make_wish(text, name)
    if wish:
        return {"kind": "make", "wish": wish}
    t = " " + re.sub(r"[’`]", "'", text.lower()) + " "
    for action, rx in EXTRA + intent.ACTIVITIES:
        if re.search(rx, t):
            if action == "water" and re.search(r"\bgarden\b|\bplants\b", t):
                action = "tend"
            if action in NOT_GOALS:
                return None
            return {"kind": "action", "action": action}
    return None


def in_his_words(text, name=""):
    """'Pip, could you practise your ukulele more?' -> 'practise my ukulele more'."""
    t = re.sub(r"[’`]", "'", text.lower()).strip(" .!?")
    if name:
        t = re.sub(rf"\b{re.escape(name.lower())}\b[,:!]?\s*", "", t)
    for _ in range(3):
        t = re.sub(r"^(please|pls|ok(ay)?|hey|so|maybe|why not|try to|could you|can you|would you|will you|"
                   r"i'?d love (it if )?you to|i'?d like you to|i want you to|you should|you could|how about you|"
                   r"have a go at|have a try at)\b[ ,]*", "", t).strip()
    t = re.sub(r"\b(for me|please|pls)\b", "", t)
    t = re.sub(r"\byourself\b", "myself", re.sub(r"\byour\b", "my", re.sub(r"\byou\b", "me", t)))
    return " ".join(t.split())[:80] or "something you asked"


def out_of_season(action, season):
    """The season an activity has to wait for, or None if he can do it now(ish)."""
    when = SEASON_ONLY.get(action)
    return None if not when or season in when else when[0]


class Threads:
    def __init__(self, inner, hobbies=None, rng=None):
        self.inner = inner          # threads live in inner.d, which is replaced when another Pip is loaded
        self.hobbies = hobbies      # for hobby threads' progress (only written when you give him a new hobby)
        self.rng = rng or random.Random()
        self.on_done = None         # set by main: (thread) -> his memory, timeline and feelings react

    # ---------- storage ----------
    @property
    def d(self):
        d = self.inner.d
        d.setdefault("threads", [])
        d.setdefault("thread_log", [])
        d.setdefault("thread_keys", [])
        return d

    def all(self):
        return self.d["threads"]

    def active(self):
        return [t for t in self.all() if t["status"] == "active"]

    def paused(self):
        return [t for t in self.all() if t["status"] == "paused"]

    def log(self, text, now=None):
        self.d["thread_log"] = (self.d["thread_log"] + [{"t": now or time.time(), "text": text[:160]}])[-50:]

    # ---------- starting one ----------
    def start(self, kind, what, why, steps, key, source="own", links=None, now=None):
        """A new thread, unless he's already had this one (one per season, per thing...). Returns it or None."""
        now = now or time.time()
        if key in self.d["thread_keys"]:
            return None
        self.d["thread_keys"] = (self.d["thread_keys"] + [key])[-300:]
        t = {"id": uuid.uuid4().hex[:6], "kind": kind, "what": what[:100], "why": why[:160], "source": source,
             "key": key, "started": now, "last": now, "status": "active" if len(self.active()) < MAX_ACTIVE else "paused",
             "paused_at": None, "paused_why": None, "steps": [{"action": a, "need": n, "done": 0} for a, n in steps],
             "links": links or {}, "done_at": None}
        if t["status"] == "paused":
            t["paused_at"], t["paused_why"] = now, "full"
        self.all().append(t)
        self.log(f"new: {t['what']}" + ("" if t["status"] == "active" else " (waiting: his head's full)"), now)
        return t

    def on_event(self, ev):
        """inner.emit listener: the moments in his life that start threads."""
        kind = ev.get("kind")
        if kind == "made_thing" and ev.get("name"):
            name = ev["name"]
            recent_make = any(t["kind"] == "make" and t["status"] == "done" and ev["t"] - (t["done_at"] or 0) < 2 * 3600
                              for t in self.all())
            if recent_make or self.rng.random() >= MAKE_CHANCE:
                return   # (not every thing he makes, and not straight after finishing one: no endless "better better")
            self.start("make", f"make an even better {name.lower()}", f"I made {name} and I think I could do it better",
                       [("make", 1)], key=f"make-{name.lower()}", links={"wish": f"an even better {name.lower()}"},
                       now=ev["t"])
        elif kind == "project_started" and ev.get("topic") and self.hobbies:
            i = self.hobbies.find(ev["topic"])
            if i:
                self.hobby(i, ev["t"])

    def hobby(self, i, now=None):
        """His big hobby project is on his mind (linked to hobbies.py, which keeps the real progress)."""
        return self.start("hobby", f"learn about {i['topic']} properly", i.get("why") or "I can't stop thinking about it",
                          [("research", 1)], key=f"hobby-{i['id']}", links={"hobby": i["id"]}, now=now)

    def garden(self, season, year, now=None):
        """A garden goal for the season, once per season (called often; does nothing if he's had it)."""
        what, why, steps = GARDEN[season]
        return self.start("garden", what, why, steps, key=f"garden-{year}-{season}",
                          links={"season": f"{year}-{season}"}, now=now)

    # ---------- making progress ----------
    def pull(self, action):
        """How much his threads draw him towards an action (1.0 = no effect)."""
        m = 1.0
        for t in self.active():
            if any(s["action"] == action and s["done"] < s["need"] for s in t["steps"]):
                m = max(m, PULL_OWNER if t["source"] == "owner" else PULL_OWN)
        return m

    def on_action(self, action, detail=None, now=None):
        """An action finished: matching steps go up. Returns threads that finished."""
        now = now or time.time()
        detail = detail or {}
        finished = []
        for t in self.active():
            if t["kind"] == "hobby":
                continue   # progress comes from the hobby itself (sessions on his learning list)
            if t["kind"] == "make" and t["source"] != "owner" and detail.get("asked"):
                continue   # making what you asked for isn't the better one he had in mind
            step = next((s for s in t["steps"] if s["action"] == action and s["done"] < s["need"]), None)
            if not step:
                continue
            step["done"] += 1
            t["last"] = now
            done, need = self.progress(t)
            self.log(f"{action} → {t['what']} ({done}/{need})", now)
            if done >= need:
                self._finish(t, now)
                finished.append(t)
        return finished

    def make_wish(self):
        """When he makes something on his own, a make thread says what. Returns (wish, whose idea) or (None, None):
        whose is "owner" if you gave him the idea, else "own"."""
        t = next((t for t in self.active() if t["kind"] == "make"), None)
        return (t["links"].get("wish"), "owner" if t["source"] == "owner" else "own") if t else (None, None)

    # ---------- the owner gives him something to think about ----------
    def give(self, text, owner, season, name="", picked=None, now=None):
        """You give him a thread. Returns (thread or None, what he says). He only takes on things he can really do
        in his cottage, says so honestly if he can't, and waits for room if his head is full.
        picked: what the brain thought you meant, used only when the word rules find nothing."""
        now = now or time.time()
        text = " ".join(str(text).split())[:120]
        if not text:
            return None, "hm? what should I think about?"
        u = understand(text, name) or picked
        if not u:
            return None, (f"hmm, I'm not sure how I'd do that in my cottage. could you put it another way? "
                          f"(something like learning about a thing, making something, cooking, drawing or gardening)")
        what = in_his_words(text, name)
        why = f"{owner} asked me to, and I'd love to"
        busy = lambda t: t["source"] == "owner" and t["status"] in ("active", "paused")
        if u["kind"] == "hobby":
            if not self.hobbies:
                return None, "I can't look into things right now."
            i = self.hobbies.find(u["topic"]) or self.hobbies.adopt(u["topic"], f"{owner} got me interested in it", "owner")
            if any(t["links"].get("hobby") == i["id"] and t["status"] in ("active", "paused") for t in self.all()):
                return None, f"ooh, {i['topic']} is already on my mind! I'm working on it."
            t = self.start("hobby", f"learn about {i['topic']}", why, [("research", 1)], key=f"owner-{uuid.uuid4().hex[:6]}",
                           source="owner", links={"hobby": i["id"]}, now=now)
        elif u["kind"] == "make":
            if any(busy(t) and t["kind"] == "make" and t["links"].get("wish") == u["wish"] for t in self.all()):
                return None, f"I haven't forgotten! {u['wish']} is already on my mind."
            t = self.start("make", f"make {u['wish']}", why, [("make", 1)], key=f"owner-{uuid.uuid4().hex[:6]}",
                           source="owner", links={"wish": u["wish"]}, now=now)
        else:
            a = u["action"]
            wait = out_of_season(a, season)
            if wait:
                return None, f"I'd love to, but that'll have to wait until {wait}. ask me again then?"
            if any(busy(t) and t["steps"][0]["action"] == a for t in self.all()):
                return None, "that's already on my mind! I'm working on it."
            t = self.start("owner", what, why, [(a, OWNER_STEPS)], key=f"owner-{uuid.uuid4().hex[:6]}",
                           source="owner", now=now)
        if t["status"] == "paused":
            return t, "my head's quite full right now, but I'll think about it as soon as I finish something. promise."
        return t, random.choice([f"ooh, yes! I'll {t['what']}.", f"okay! {t['what']}, that's on my mind now.",
                                 f"I like that idea. I'll {t['what']}!"])

    def remove(self, tid, now=None):
        """You can take back a thread you gave him (his own he finishes or lets go himself). True if removed."""
        t = next((t for t in self.all() if t["id"] == tid), None)
        if not t or t["source"] != "owner" or t["status"] not in ("active", "paused"):
            return False
        self._drop(t, now or time.time(), "you took it back")
        return True

    def progress(self, t):
        if t["kind"] == "hobby" and self.hobbies:
            i = next((i for i in self.hobbies.d["interests"] if i["id"] == t["links"].get("hobby")), None)
            if i and i["plan"]:
                return sum(p["done"] for p in i["plan"]), len(i["plan"])
            return 0, 1
        return sum(min(s["done"], s["need"]) for s in t["steps"]), sum(s["need"] for s in t["steps"])

    def _finish(self, t, now):
        t["status"], t["done_at"] = "done", now
        self.log(f"done: {t['what']}!", now)
        if self.on_done:
            try:
                self.on_done(t)
            except Exception as e:
                print("thread on_done:", repr(e))

    # ---------- the passing of time ----------
    def tick(self, season, year, now=None):
        """Every minute or so: hobby threads catch up, old ones pause or end, waiting ones get their turn."""
        now = now or time.time()
        self.garden(season, year, now)
        cur = self.hobbies.current() if self.hobbies else None
        if cur:
            self.hobby(cur, now)   # (a Pip who was already into something before threads existed)
        for t in list(self.all()):
            if t["status"] not in ("active", "paused"):
                continue
            if t["kind"] == "hobby" and self.hobbies:
                i = next((i for i in self.hobbies.d["interests"] if i["id"] == t["links"].get("hobby")), None)
                if i is None:
                    self._drop(t, now, "")
                    continue
                if i.get("last", 0) > t["last"]:
                    t["last"] = i["last"]
                if i["status"] == "mastered":
                    self._finish(t, now)
                    continue
            if t["kind"] == "garden" and t["links"].get("season") != f"{year}-{season}":
                self._drop(t, now, "the season ended before I finished")
                continue
            if t["status"] == "active" and now - t["last"] > PAUSE_AFTER:
                t["status"], t["paused_at"], t["paused_why"] = "paused", now, "stale"
                self.log(f"put aside for now: {t['what']}", now)
            elif t["status"] == "paused" and t["paused_at"] and now - t["paused_at"] > DROP_AFTER:
                self._drop(t, now, "")
        # only the ones that were waiting for room come back by themselves; ones he put aside stay aside
        waiting = lambda: [t for t in self.paused() if t.get("paused_why") == "full"]
        while len(self.active()) < MAX_ACTIVE and waiting():
            t = min(waiting(), key=lambda t: t["paused_at"] or t["started"])
            t["status"], t["paused_at"], t["paused_why"], t["last"] = "active", None, None, now
            self.log(f"back on his mind: {t['what']}", now)
        self._trim()

    def _drop(self, t, now, why):
        t["status"], t["done_at"] = "dropped", now
        self.log(f"let go: {t['what']}" + (f" ({why})" if why else ""), now)

    def _trim(self):
        old = [t for t in self.all() if t["status"] in ("done", "dropped")]
        if len(old) > KEEP_DONE:
            gone = {id(t) for t in sorted(old, key=lambda t: t["done_at"] or 0)[:len(old) - KEEP_DONE]}
            self.d["threads"] = [t for t in self.all() if id(t) not in gone]

    # ---------- what goes in his head, and on screen ----------
    def block(self, compact=False):
        act = self.active()
        if not act:
            return ""
        lines = []
        for t in act[:3 if compact else MAX_ACTIVE]:
            done, need = self.progress(t)
            by = " (something your person asked you to do)" if t["source"] == "owner" else ""
            lines.append(f"- {t['what']}{by}: {t['why']} ({done} of {need} done)")
        return ("ON YOUR MIND (real things you're working towards over the next few days; mention them naturally "
                "when they fit, never claim progress you haven't made):\n" + "\n".join(lines) + "\n")

    def public(self):
        def row(t):
            done, need = self.progress(t)
            return {"id": t["id"], "kind": t["kind"], "what": t["what"], "why": t["why"], "source": t["source"],
                    "status": t["status"], "paused_why": t.get("paused_why"), "done": done, "need": need,
                    "started": t["started"], "done_at": t["done_at"]}
        return {"active": [row(t) for t in self.active()], "paused": [row(t) for t in self.paused()],
                "done": [row(t) for t in sorted((t for t in self.all() if t["status"] == "done"),
                                                key=lambda t: -(t["done_at"] or 0))[:10]],
                "log": list(reversed(self.d["thread_log"][-12:]))}
