"""Threads: the things on Pip's mind. Goals he works towards across days, a few at a time.

A thread is a plain record kept in inner.json (so save slots keep it): what it is, why he cares, a few steps
("tend the beds x4"), and links (a hobby, a friend, a thing he made). Threads start from things that really
happen in his life (a new season, something he made, a hobby that takes hold), using plain rules, so they work
without any brain. The brain never creates, finishes or changes them.

They don't force anything. An active thread makes the actions that move it forward a bit more appealing
(see pull()), and when an action finishes, the matching step goes up. Eating and sleeping still come first,
and he still likes variety.

Kinds in this first step: garden (one per season), make (a better version of something he made) and hobby
(his big project, linked from hobbies.py, never copied). Letter and owner-given threads come later.
"""
import random
import time
import uuid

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


class Threads:
    def __init__(self, inner, hobbies=None, rng=None):
        self.inner = inner          # threads live in inner.d, which is replaced when another Pip is loaded
        self.hobbies = hobbies      # for hobby threads' progress (read, never written)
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
            if t["kind"] == "make" and detail.get("asked"):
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
        """When he makes something on his own, a make thread says what (a better version of an earlier thing)."""
        t = next((t for t in self.active() if t["kind"] == "make"), None)
        return t["links"].get("wish") if t else None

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
