"""Pip's calendar: what he planned each day, what he actually did, and his diary, kept day by day for good.

His memories roll over after a while (the newest few hundred), but the calendar keeps a short line for
everything he did, so you can look back at any day of his life.
"""
import random
import time

from .config import CFG, now_local
from .crafts import as_dict


class LifeCalendar:
    def __init__(self, path, store):
        self.path, self.store = path, store
        self.d = store.read_json(path, None) or {"days": {}}

    def save(self):
        self.store.write_json(self.path, self.d, backup=False)

    def _day(self, key):
        return self.d["days"].setdefault(key, {"did": [], "plan": [], "mood": ""})

    def log(self, text, t=None):
        t = t or time.time()
        day = self._day(time.strftime("%Y-%m-%d", time.localtime(t)))
        day["did"].append([t, text[:200]])
        day["did"] = day["did"][-150:]
        self.save()

    def today(self):
        return self._day(now_local().strftime("%Y-%m-%d"))

    def needs_plan(self):
        d = now_local()
        return 7 <= d.hour < 21 and not self.today()["plan"]

    def plan_line(self):
        p = self.today()["plan"]
        if not p:
            return ""
        return "Your plan for today (you wrote it this morning): " + "; ".join(
            f"{x['what']}{' (done!)' if x.get('done') else ''}" for x in p) + ".\n"

    async def make_plan(self, brain, context, project):
        """In the morning he plans his day, like a person would."""
        items, mood = [], ""
        if brain and brain.connected and brain.spare():
            prompt = (f"{context}\n\nIt's morning. Plan your day: 3 to 5 things you want to do today, in your own "
                      f"words, like a little to-do list in your calendar. "
                      f"{'Your big project right now is ' + project + ', so make time for it. ' if project else ''}"
                      f"Mix it up: your project, home things, the garden, something fun.\n"
                      f'Reply with JSON only: {{"plan": ["...", "..."], "mood": "<how you feel this morning, a few words>"}}')
            try:
                d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=250))
                items = [str(x).strip()[:80] for x in (d.get("plan") or []) if str(x).strip()][:5]
                mood = str(d.get("mood", ""))[:60]
            except Exception:
                items = []
        if not items:
            items = ([f"work on my {project} project"] if project else []) + random.sample(
                ["read a chapter of a book", "check the post", "water the fern", "potter in the garden",
                 "cook something nice", "draw something", "put a record on"], 3)
        day = self.today()
        day["plan"], day["mood"] = [{"what": w, "done": False} for w in items], mood
        self.save()
        return items

    def tick_off(self, text):
        """When something he did matches a plan item, it gets ticked."""
        words = {w for w in text.lower().split() if len(w) > 3}
        for p in self.today()["plan"]:
            if not p["done"] and len(words & {w for w in p["what"].lower().split() if len(w) > 3}) >= 1:
                p["done"] = True
                self.save()
                return p["what"]
        return None

    def month(self, ym):
        return {k: v for k, v in self.d["days"].items() if k.startswith(ym)}
