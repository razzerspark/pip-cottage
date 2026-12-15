"""Pip's inner life: what happens to him, how he feels about it, what stays with him, and who he's becoming.

Everything he does is reported here as a small typed event ("made_thing", "letter_read", "tune_written"...).
From those events:

- his EMOTIONS rise and slowly fade (some in hours, some over days), separately from his physical needs;
- MEMORIES THAT MATTER are kept: firsts and big life moments (spotted by simple rules, so they cost nothing),
  and sentimental ones (anything that happened while he felt very strongly);
- his CHARACTER grows: favourite foods, drinks, songs, books, shows, seasons and activities are counted from what
  he really does and how he felt doing it, and now and then (while he sleeps) written up in his own words;
- real monthly COUNTS are kept, so reviews of his life (like "Pip Wrapped") only ever use true numbers.

His starting personality is never changed: all of this grows on top of it. The brain is only asked at quiet
moments (while he sleeps) and the rest is plain rules, so it works with small brains or none at all.
"""
import math
import random
import time
import uuid

from .config import now_local

# ---------------- emotions ----------------
# how long each feeling takes to fade to half (hours)
HALF_LIFE = {"excitement": 3, "frustration": 3, "creativity": 6, "disappointment": 6, "curiosity": 8,
             "motivation": 8, "loneliness": 10, "nostalgia": 12, "anticipation": 12, "contentment": 18,
             "pride": 24, "affection": 24}
WORDS = {"excitement": "excited", "frustration": "a bit frustrated", "creativity": "full of ideas",
         "disappointment": "a little disappointed", "curiosity": "curious", "motivation": "motivated",
         "loneliness": "a bit lonely", "nostalgia": "nostalgic", "anticipation": "looking forward to something",
         "contentment": "content", "pride": "proud", "affection": "full of warm feelings"}

# what each kind of moment does to him
EVENT_FEELS = {
    "letter_read": {"affection": 25, "contentment": 15, "loneliness": -25},
    "letter_from_owner": {"affection": 35, "excitement": 20, "loneliness": -35},
    "made_thing": {"pride": 25, "creativity": 20},
    "drew": {"creativity": 12, "contentment": 6},
    "tune_written": {"pride": 30, "creativity": 25, "excitement": 15},
    "practised": {"motivation": 6, "contentment": 5},
    "learned": {"curiosity": 15, "excitement": 6, "motivation": 5},
    "project_started": {"curiosity": 25, "anticipation": 20, "motivation": 20},
    "project_finished": {"pride": 50, "contentment": 30},
    "thread_done": {"pride": 20, "contentment": 20, "motivation": 10},
    "website": {"pride": 30, "excitement": 15},
    "harvest": {"pride": 25, "contentment": 25},
    "picked_veg": {"contentment": 8},
    "owner_loved": {"affection": 30, "pride": 25},
    "owner_chat": {"affection": 6, "loneliness": -20},
    "photo_shown": {"curiosity": 20, "affection": 15},
    "gift": {"excitement": 30, "affection": 25, "loneliness": -15},
    "request_denied": {"disappointment": 20},
    "reminisced": {"nostalgia": 35, "contentment": 15},
    "dreamt": {"curiosity": 6},
    "season_change": {"excitement": 15, "nostalgia": 12, "anticipation": 10},
    "cooked": {"contentment": 10, "creativity": 5},
    "read_book": {"contentment": 8, "curiosity": 6},
    "campfire": {"contentment": 14}, "stargazed": {"curiosity": 12, "contentment": 10},
    "watched": {"contentment": 5}, "listened": {"contentment": 8, "creativity": 4},
}

# feelings nudge what he chooses to do (multipliers on his own choices)
EMOTION_PULLS = {
    "creativity": {"draw": 1.6, "make": 1.6, "compose": 1.6, "practise": 1.3},
    "curiosity": {"research": 1.6, "stargaze": 1.4, "gaze": 1.3, "read": 1.3, "greenhouse": 1.2},
    "motivation": {"research": 1.5, "practise": 1.4, "website": 1.4, "compose": 1.2},
    "nostalgia": {"reminisce": 2.2, "listen": 1.4, "read": 1.2},
    "contentment": {"campfire": 1.3, "pond": 1.3, "cocoa": 1.3, "listen": 1.2},
    "loneliness": {"reminisce": 1.5, "campfire": 1.2, "listen": 1.3, "gaze": 1.3},
    "frustration": {"flowers": 1.4, "pond": 1.4, "wander": 1.4, "bees": 1.3},
    "pride": {"admire": 1.8, "website": 1.3},
    "excitement": {"make": 1.2, "compose": 1.2, "research": 1.2},
}

# ---------------- memories that matter ----------------
# the first time each of these happens is one of the big moments of his life
FIRSTS = {
    "made_thing": "the first thing I ever made: {name}",
    "tune_written": "the very first tune I wrote, \"{title}\"",
    "harvest": "my first proper harvest from my own garden",
    "letter_read": "my first ever letter, from {who}",
    "letter_from_owner": "the first letter {owner} ever wrote me",
    "project_finished": "finishing my first big project: {topic}",
    "project_started": "the day I got into {topic}",
    "website": "making my very first website, about {topic}",
    "photo_shown": "the first picture {owner} ever showed me ({caption})",
    "gift": "my first present from {owner}: {item}",
    "owner_loved": "the first time {owner} loved something I made ({title})",
    "drew": "my first drawing: {idea}",
}
ANNIVERSARIES = [(7, "my first week in the cottage"), (30, "a whole month in the cottage"),
                 (100, "my hundredth day in the cottage"), (365, "a whole year in the cottage!")]

TALLY = {"cooked": "food", "read_book": "book", "watched": "show", "listened": "song", "drink": "drink"}


def _decay(v, hours, half):
    return v * math.pow(0.5, hours / half)


class InnerLife:
    def __init__(self, path, store):
        self.path, self.store = path, store
        self.d = store.read_json(path, None) or {}
        for k, v in (("events", []), ("counts", {}), ("hours", {}), ("feel", {}), ("why", {}), ("feel_t", time.time()),
                     ("milestones", []), ("firsts", []), ("dreams", []), ("tallies", {}), ("character", {}),
                     ("character_at", 0), ("later", []), ("away", None), ("last_season", ""), ("reflections", []),
                     ("threads", []), ("thread_log", []), ("thread_keys", [])):
            self.d.setdefault(k, v)
        self.owner = "friend"
        self.listeners = []

    def save(self):
        self.store.write_json(self.path, self.d, backup=False)

    # ---------- the event feed ----------
    def emit(self, kind, text="", **data):
        """Something happened. Everything that cares about it reacts here."""
        t = time.time()
        ev = {"id": uuid.uuid4().hex[:6], "t": t, "kind": kind, "text": text[:200], **{k: v for k, v in data.items() if v is not None}}
        self.d["events"] = (self.d["events"] + [ev])[-400:]
        month = time.strftime("%Y-%m", time.localtime(t))
        c = self.d["counts"].setdefault(month, {})
        c[kind] = c.get(kind, 0) + 1
        if data.get("hours") and data.get("topic"):
            h = self.d["hours"].setdefault(month, {})
            h[data["topic"]] = round(h.get(data["topic"], 0) + data["hours"], 1)
        self.feel(EVENT_FEELS.get(kind, {}), why=text or kind)
        strong = self._first(kind, data, text) or self._sentimental(kind, text)
        self._tally(kind, data)
        for fn in self.listeners:
            try:
                fn(ev)
            except Exception as e:
                print("listener failed:", repr(e))
        self.save()
        return strong

    # ---------- emotions ----------
    def tick(self, needs, hours):
        """Feelings fade with time; low company slowly brings loneliness, a full day brings contentment."""
        f = self.d["feel"]
        for k in list(f):
            f[k] = _decay(f[k], hours, HALF_LIFE.get(k, 8))
            if f[k] < 1:
                del f[k]
        if needs.get("social", 50) < 25:
            f["loneliness"] = min(100, f.get("loneliness", 0) + 6 * hours)
            self.d["why"].setdefault("loneliness", "a quiet spell with not much company")
        if min(needs.values()) > 60:
            f["contentment"] = min(100, f.get("contentment", 0) + 4 * hours)

    def feel(self, changes, why=""):
        f = self.d["feel"]
        for k, v in changes.items():
            cur = f.get(k, 0)
            if v > 0:   # feelings fill up more slowly the stronger they already are, so nothing snowballs to 100
                v *= max(0.15, 1 - cur / 110)
            f[k] = max(0.0, min(100.0, cur + v))
            if v > 0 and why:
                self.d["why"][k] = why[:120]

    def feelings(self, n=3, floor=15):
        return sorted(((k, v) for k, v in self.d["feel"].items() if v >= floor), key=lambda kv: -kv[1])[:n]

    def mood_line(self):
        top = self.feelings()
        if not top:
            return "calm"
        return ", ".join(("very " if v > 70 else "") + WORDS[k] for k, v in top)

    def pull(self, action):
        """How much his feelings draw him towards an activity (1.0 = no effect)."""
        m = 1.0
        for k, v in self.d["feel"].items():
            if v >= 20 and action in EMOTION_PULLS.get(k, {}):
                m *= 1 + (EMOTION_PULLS[k][action] - 1) * min(1.0, v / 70)
        return m

    # ---------- memories that matter ----------
    def _first(self, kind, data, text):
        if kind not in FIRSTS or kind in self.d["firsts"]:
            return None
        self.d["firsts"].append(kind)
        vals = {"owner": self.owner, **{k: v for k, v in data.items() if isinstance(v, str)}}
        try:
            what = FIRSTS[kind].format_map(_Blank(vals))
        except Exception:
            what = text
        return self.keep(what, "life_event", weight=80)

    MEANINGFUL = {"letter_read", "letter_from_owner", "owner_loved", "gift", "photo_shown", "project_finished",
                  "harvest", "tune_written", "made_thing", "website", "season_change", "thread_done"}

    def _sentimental(self, kind, text):
        """A meaningful moment that happened while he felt something strongly stays with him (never the same one twice)."""
        top = self.feelings(1, floor=65)
        if not (text and top and kind in self.MEANINGFUL and random.random() < 0.6):
            return None
        if any(m["text"] == text[:200] for m in self.d["milestones"]):
            return None
        if True:
            return self.keep(text, "sentimental", weight=40 + top[0][1] / 2, feeling=top[0][0])
        return None

    def keep(self, text, kind, weight=50, feeling=None):
        m = {"id": uuid.uuid4().hex[:6], "t": time.time(), "text": text[:200], "type": kind, "weight": round(weight),
             "feeling": feeling or (self.feelings(1) or [("", 0)])[0][0], "recalled": 0}
        self.d["milestones"].append(m)
        self.d["milestones"] = sorted(self.d["milestones"], key=lambda x: -x["weight"])[:150]
        return m

    def check_dates(self, born):
        """Anniversaries and calendar firsts (first Christmas, first snow...) are life events too."""
        days, d = int((time.time() - born) // 86400), now_local()
        for n, what in ANNIVERSARIES:
            key = f"anniv-{n}"
            if days >= n and key not in self.d["firsts"]:
                self.d["firsts"].append(key)
                self.keep(what, "life_event", weight=70)
                self.feel({"contentment": 20, "nostalgia": 15}, why=what)
        if d.month == 12 and d.day == 25 and "christmas" not in self.d["firsts"]:
            self.d["firsts"].append("christmas")
            self.keep("my very first Christmas in the cottage", "life_event", weight=85)
            self.feel({"excitement": 40, "affection": 25}, why="Christmas!")

    def season_seen(self, season):
        """A new season is a little event; the first of each is a life moment."""
        if season == self.d["last_season"]:
            return False
        first_time = f"season-{season}" not in self.d["firsts"]
        had = bool(self.d["last_season"])
        self.d["last_season"] = season
        if had:
            self.emit("season_change", f"{season} arrived")
        if first_time and had:
            self.d["firsts"].append(f"season-{season}")
            self.keep({"winter": "my first winter: snow on the garden", "spring": "my first spring: blossom everywhere",
                       "summer": "my first summer in the garden", "autumn": "my first autumn: leaves everywhere"}[season],
                      "life_event", weight=60)
        self.save()
        return True

    def to_remember(self):
        """Pick a memory to look back on: the important ones, and ones he hasn't thought about in a while."""
        ms = [m for m in self.d["milestones"] if time.time() - m["t"] > 2 * 3600]
        if not ms:
            return None
        w = [m["weight"] / (1 + m["recalled"]) for m in ms]
        m = random.choices(ms, weights=w)[0]
        m["recalled"] += 1
        self.save()
        return m

    # ---------- who he's becoming ----------
    def _tally(self, kind, data):
        cat = TALLY.get(kind)
        name = data.get("name") or data.get("title")
        if not cat or not name:
            return
        joy = sum(v for k, v in self.d["feel"].items() if k in ("contentment", "excitement", "affection", "pride"))
        t = self.d["tallies"].setdefault(cat, {})
        n, j = t.get(name, [0, 0])
        t[name] = [n + 1, round(j + joy / 100, 2)]
        season = data.get("season")
        if season:
            s = self.d["tallies"].setdefault("season", {})
            n, j = s.get(season, [0, 0])
            s[season] = [n + 1, round(j + joy / 100, 2)]

    def favourites(self, n=2):
        out = {}
        for cat, items in self.d["tallies"].items():
            ranked = sorted(items.items(), key=lambda kv: -(kv[1][0] + 2 * kv[1][1]))
            if ranked and ranked[0][1][0] >= 2:
                out[cat] = [k for k, _ in ranked[:n]]
        return out

    async def write_up(self, brain, base_personality, recent):
        """Now and then (while he sleeps) he thinks about who he's become. Returns True if it changed."""
        if time.time() - self.d["character_at"] < 6 * 86400 or not brain or not brain.connected or not brain.spare():
            return False
        favs = self.favourites(3)
        mem = "; ".join(m["text"] for m in sorted(self.d["milestones"], key=lambda m: -m["t"])[:8])
        prompt = (f"Your original personality (this never changes, it's the heart of you):\n{base_personality[:900]}\n\n"
                  f"What you've actually been doing and loving lately: {favs or 'not much yet'}.\n"
                  f"Moments that mattered: {mem or 'none yet'}.\nWhat happened recently: {recent}\n\n"
                  f"It's night and you're thinking about who you're becoming. Keep everything true to your original "
                  f"personality and to what really happened; small, gradual changes only.\n"
                  f'Write everything about yourself in the first person or as plain things (\"winter evenings\", not \"his ukulele\").\n'
                  f'Reply with JSON only: {{"humour": "<your sense of humour, one line>", "loves": ["<up to 5 things>"], '
                  f'"dislikes": ["<up to 3 small things>"], "quirks": ["<up to 3 little habits or quirks>"], '
                  f'"comforts": ["<up to 3 comforting routines>"], "dream_for_the_future": "<one line>"}}')
        try:
            from .crafts import as_dict
            d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=400))
        except Exception:
            return False
        clean = lambda xs, n: [str(x).strip()[:80] for x in (xs or []) if str(x).strip()][:n]
        before = self.d["character"]
        self.d["character"] = {"humour": str(d.get("humour", ""))[:120], "loves": clean(d.get("loves"), 5),
                               "dislikes": clean(d.get("dislikes"), 3), "quirks": clean(d.get("quirks"), 3),
                               "comforts": clean(d.get("comforts"), 3),
                               "future": str(d.get("dream_for_the_future", ""))[:140], "since": time.time()}
        self.d["character_history"] = (self.d.get("character_history", []) + ([before] if before else []))[-20:]
        self.d["character_at"] = time.time()
        self.save()
        return True

    # ---------- what goes in his head ----------
    def block(self, compact=False):
        out = []
        top = self.feelings(2 if compact else 3)
        if top:
            why = "; ".join(f"{WORDS[k]} ({self.d['why'].get(k, '')})" for k, _ in top)
            out.append(f"HOW YOU FEEL INSIDE (separate from hunger or tiredness; let it gently colour how you talk and "
                       f"what you do): {why}. However you feel, never guilt-trip anyone or ask them to stay or come back "
                       f"more; if you're lonely, you write letters, play music or potter about.")
        ms = sorted(self.d["milestones"], key=lambda m: -m["weight"])[:3 if compact else 6]
        if ms:
            out.append("MOMENTS THAT MATTER TO YOU (real things that happened): " + "; ".join(
                f"{m['text']} ({time.strftime('%d %b %Y', time.localtime(m['t']))})" for m in ms))
        favs = self.favourites()
        ch = self.d["character"]
        bits = [f"favourite {k}: {', '.join(v)}" for k, v in favs.items()]
        if ch:
            bits += ([f"your humour: {ch['humour']}"] if ch.get("humour") else []) + \
                    ([f"you love {', '.join(ch['loves'])}"] if ch.get("loves") else []) + \
                    ([f"you're not keen on {', '.join(ch['dislikes'])}"] if ch.get("dislikes") else []) + \
                    ([f"your quirks: {', '.join(ch['quirks'])}"] if ch.get("quirks") else []) + \
                    ([f"comforting routines: {', '.join(ch['comforts'])}"] if ch.get("comforts") else []) + \
                    ([f"one day you'd love to: {ch['future']}"] if ch.get("future") else [])
        if bits:
            out.append("WHO YOU'VE BECOME (grown from your own experiences, on top of your personality): " + "; ".join(bits) + ".")
        dream = self.d["dreams"][-1] if self.d["dreams"] else None
        if dream and time.time() - dream["t"] < 20 * 3600:
            out.append(f"LAST NIGHT YOU DREAMT (a dream, not something that happened): {dream['dream']}")
        return ("\n".join(out) + "\n") if out else ""

    def public(self):
        return {"feelings": [{"name": k, "word": WORDS[k], "level": round(v), "why": self.d["why"].get(k, "")}
                             for k, v in self.feelings(6, floor=10)],
                "milestones": sorted(self.d["milestones"], key=lambda m: -m["t"])[:60],
                "dreams": list(reversed(self.d["dreams"][-30:])), "favourites": self.favourites(3),
                "character": self.d["character"], "away": self.d["away"],
                "reflections": list(reversed(self.d["reflections"][-20:]))}

    def month_counts(self, ym):
        return {"counts": self.d["counts"].get(ym, {}), "hours": self.d["hours"].get(ym, {})}


class _Blank(dict):
    def __missing__(self, k):
        return "something"


# ---------------- dreams ----------------
DREAM_BITS = {
    "places": ["a library made of clouds", "the bottom of the koi pond", "Grandma's cottage, but upside down",
               "a train made of teacups", "the moon's back garden", "a forest where the trees hummed",
               "Mr Bramble's house, which was enormous inside", "a lighthouse full of jam jars"],
    "things": ["I could fly backwards", "all the books were whispering", "Fenwick was the king of the pond",
               "the stars came down to listen to my ukulele", "it snowed sunflowers", "Cousin Wren was teaching me to sail",
               "my drawings came to life", "the fern grew all the way to the sky"],
    "endings": ["then I woke up.", "and then the kettle whistled and I woke up.", "I don't remember the end.",
                "it was lovely.", "it was very confusing.", "I want to go back."],
}


def template_dream(interest=None):
    r = random.Random()
    middle = (f"and somehow it was all about {interest}" if interest and r.random() < 0.5 else r.choice(DREAM_BITS["things"]))
    return f"I was in {r.choice(DREAM_BITS['places'])}, {middle}, {r.choice(DREAM_BITS['endings'])}"


async def night(inner, brain, today, interest=None):
    """While he sleeps: he thinks over the day (keeping what mattered), and maybe dreams. Always labelled."""
    dream, thought, keep = "", "", ""
    if brain and brain.connected and brain.spare():
        prompt = (f"You're asleep. Today: {today or 'a quiet day'}.\nYour hobby lately: {interest or 'none in particular'}.\n\n"
                  f"First, in your sleep you think the day over: what one moment mattered most, and a short thought about "
                  f"your life. Then you dream: a short, gentle, fictional dream (2-3 sentences, first person, dreamlike "
                  f"and a bit silly or magical), maybe touching on today or your hobbies or friends.\n"
                  f'Reply with JSON only: {{"mattered": "<the moment from today that mattered most, or empty>", '
                  f'"thought": "<a quiet thought about your life, one sentence>", "dream": "<the dream>", "title": "<a 2-4 word title>"}}')
        try:
            from .crafts import as_dict
            d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=300))
            dream, thought, keep = str(d.get("dream", ""))[:400], str(d.get("thought", ""))[:200], str(d.get("mattered", ""))[:200]
            title = str(d.get("title", "") or "A dream")[:40]
        except Exception:
            dream = ""
    if not dream:
        if random.random() > 0.6:
            return None
        dream, title = template_dream(interest), "A dream"
    if keep:
        inner.keep(keep, "sentimental", weight=55)
    if thought:
        inner.d["reflections"].append({"t": time.time(), "text": thought})
    entry = {"id": uuid.uuid4().hex[:6], "t": time.time(), "title": title, "dream": dream, "told": False}
    inner.d["dreams"].append(entry)
    inner.d["dreams"] = inner.d["dreams"][-120:]
    inner.save()
    return entry
