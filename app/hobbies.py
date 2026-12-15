"""Pip's hobbies: things he gets curious about, looks into, learns, and makes little websites about.

Interests come from two places: things his person talks about and loves (so he can share them), and his own
curiosity (his books, his garden, a show he watched). He looks into them at his little table: online if the
person has allowed it (only Wikipedia and DuckDuckGo, and every search is listed on his hobbies page), or from
what he already knows, which is clearly marked as not checked. What he learns is kept with its source.

Some interests fade, and some take hold. When one really takes hold, he builds a small website about it. The
sites live in his own folder and are shown with scripts switched off, so a page he writes can never do anything
except be looked at.
"""
import html
import re
import time
import uuid

from .config import CFG
from .crafts import as_dict


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or uuid.uuid4().hex[:6]


MIN_SESSIONS, MIN_FACTS = 8, 15   # he doesn't call something "learnt" after an afternoon


class Hobbies:
    def __init__(self, path, store, sites_dir):
        self.path, self.store, self.sites = path, store, sites_dir
        self.d = store.read_json(path, None) or {"interests": [], "searches": [], "sites": []}
        for i in self.d["interests"]:          # older saves
            i.setdefault("status", "learning"); i.setdefault("plan", []); i.setdefault("sessions", 0)
            i.setdefault("hours", 0.0); i.setdefault("days", [])

    def save(self):
        self.store.write_json(self.path, self.d)

    # ---------- interests ----------
    def find(self, topic):
        t = topic.strip().lower()
        return next((i for i in self.d["interests"] if i["topic"].lower() == t
                     or t in i["topic"].lower() or i["topic"].lower() in t), None)

    def adopt(self, topic, why, source="own"):
        i = self.find(topic)
        if i:
            i["keen"] = min(100, i["keen"] + 10)
            return i
        topic = topic.strip()[:60]
        i = {"id": uuid.uuid4().hex[:8], "topic": topic[:1].upper() + topic[1:], "why": why.strip()[:200], "from": source,
             "keen": 40, "started": time.time(), "last": 0, "notes": [], "next": "",
             "status": "learning", "plan": [], "sessions": 0, "hours": 0.0, "days": []}
        self.d["interests"].append(i)
        self.d["interests"] = self.d["interests"][-30:]
        self.save()
        return i

    def current(self):
        """The project he's committed to: he sticks with it until he feels he's really learnt it."""
        learning = [i for i in self.d["interests"] if i["status"] == "learning"]
        return max(learning, key=lambda i: (i.get("focus", False), i["sessions"], i["keen"]), default=None)

    def focus(self, i):
        for x in self.d["interests"]:
            x["focus"] = x is i
        if i["status"] == "mastered":       # asked about it again: he's happy to dig back in
            i["status"] = "learning"
        self.save()

    def next_question(self, i):
        return next((p["q"] for p in i["plan"] if not p["done"]), None)

    def session(self, i, question, hours):
        for p in i["plan"]:
            if p["q"] == question:
                p["done"] = True
        i["sessions"] += 1
        i["hours"] = round(i["hours"] + hours, 1)
        day = time.strftime("%Y-%m-%d")
        if day not in i["days"]:
            i["days"].append(day)
        self.save()

    def learned(self, i, facts, sources, how, next_q=""):
        seen = {n["fact"].strip().lower() for n in i["notes"]}
        for f in facts[:3]:
            if f.strip().lower() in seen:
                continue
            src = sources[0] if sources else {}
            i["notes"].append({"t": time.time(), "fact": f.strip()[:300], "how": how,
                               "source": src.get("title", ""), "url": src.get("url", "")})
        i["notes"] = i["notes"][-40:]
        i["last"] = time.time()
        i["keen"] = min(100, i["keen"] + (8 if facts else 2))
        i["next"] = next_q[:160]
        self.save()

    def fade(self, days=1.0):
        """Only hobbies he's finished cool off a little, and never below a fond spark. He doesn't get bored of
        a project half-way: what he's learning stays exactly as important to him until he's done."""
        for i in self.d["interests"]:
            if i["status"] == "mastered" and time.time() - max(i["last"], i["started"]) > 7 * 86400:
                i["keen"] = max(40, i["keen"] - days)

    def top(self, n=4):
        return sorted(self.d["interests"], key=lambda i: -i["keen"])[:n]

    def log_search(self, q, why):
        self.d["searches"].append({"t": time.time(), "q": q[:120], "why": why[:80]})
        self.d["searches"] = self.d["searches"][-200:]
        self.save()

    # ---------- what goes in his head ----------
    def block(self, compact=False):
        tops = self.top(2 if compact else 4)
        if not tops:
            return ""
        out = ["YOUR HOBBIES AND WHAT YOU'VE LEARNED (you really did look these up):"]
        cur = self.current()
        for i in tops:
            keen = "obsessed with" if i["keen"] >= 75 else "really into" if i["keen"] >= 50 else "curious about"
            why = f" ({i['why']})" if i["why"] else ""
            if i["status"] == "mastered":
                state = " You feel you've learnt it properly now; it's one of your favourite things to talk about."
            else:
                done = sum(p["done"] for p in i["plan"])
                state = (f" {'It is your big project right now: ' if i is cur else ''}{i['hours']:g} hours over "
                         f"{len(i['days'])} days so far, {done} of {len(i['plan'])} things on your learning list done"
                         f"{', next: ' + self.next_question(i) if self.next_question(i) else ''}. You're sticking with it.")
            out.append(f"- You're {keen} {i['topic']}{why}.{state}")
            for n in i["notes"][-(1 if compact else 3):]:
                src = f" [from {n['source']}]" if n["how"] == "web" and n["source"] else " [from memory, not checked]"
                out.append(f"    · {n['fact']}{src}")
        sites = [s for s in self.d["sites"]][-3:]
        if sites:
            out.append("Websites you've made: " + "; ".join(f"'{s['title']}' (about {s['topic']})" for s in sites) + ".")
        return "\n".join(out) + "\n"

    # ---------- the brain's part ----------
    async def wonder(self, brain, context, owner_likes, recent_owner):
        """He decides what to be curious about next. Returns (interest, question) or (None, None)."""
        known = "; ".join(f"{i['topic']} (keen {int(i['keen'])}, next question: {i['next'] or 'none yet'})" for i in self.top(6))
        prompt = (f"{context}\n\nYour hobbies so far: {known or 'none yet'}.\n"
                  f"Things {CFG.OWNER_NAME} likes or has talked about: {owner_likes or 'not much yet'}.\n"
                  f"What {CFG.OWNER_NAME} said recently: {recent_owner or 'nothing'}\n\n"
                  f"You have some free time to look into something you're curious about. Pick ONE: carry on with a "
                  f"hobby you have, or start a new one. A new one can be something {CFG.OWNER_NAME} loves (so you can "
                  f"talk about it with them), or something from your own life (a book, the garden, the stars, a show). "
                  f"Then pick one specific question to look into today.\n"
                  f'Reply with JSON only: {{"topic": "<2-4 words>", "new": true or false, "why": "<why it interests '
                  f'you, one short sentence>", "because_of_owner": true or false, "question": "<a short search, 2-8 words>"}}')
        try:
            d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=200))
        except Exception:
            return None, None
        topic, q = str(d.get("topic", "")).strip()[:60], str(d.get("question", "")).strip()[:120]
        if not topic or not q:
            return None, None
        i = self.find(topic) or self.adopt(topic, str(d.get("why", "")), "owner" if d.get("because_of_owner") else "own")
        return i, q

    async def make_plan(self, brain, i):
        """What he wants to learn about it, from the basics to the deep end."""
        prompt = (f"You've decided to really get into {i['topic']} ({i['why']}). You're going to stick with it for "
                  f"days, until you feel you know it properly. Write your learning list: 8 to 12 things to find out, "
                  f"from the basics to the deep, detailed stuff. Each one a short search (2-8 words).\n"
                  f'Reply with JSON only: {{"plan": ["...", "..."]}}')
        try:
            d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=400))
            items = [str(x).strip()[:120] for x in (d.get("plan") or []) if str(x).strip()][:12]
        except Exception:
            items = []
        items = items or [f"what is {i['topic']}", f"history of {i['topic']}", f"how {i['topic']} works",
                          f"famous {i['topic']}", f"{i['topic']} for beginners", f"interesting facts about {i['topic']}"]
        i["plan"] += [{"q": q, "done": False} for q in items]
        self.save()

    async def reflect(self, brain, i):
        """His list is done. Has he really learnt it, or is there more he wants to know? True if he's finished."""
        if i["sessions"] < MIN_SESSIONS or len(i["notes"]) < MIN_FACTS:
            more = [f"more about {i['next']}"] if i.get("next") else []
        else:
            facts = "\n".join(f"- {n['fact']}" for n in i["notes"][-25:])
            prompt = (f"You've spent {i['hours']:g} hours over {len(i['days'])} days learning about {i['topic']}. Here's "
                      f"what you've learned:\n{facts}\n\nBe honest with yourself: do you genuinely feel you've learnt "
                      f"everything you wanted to about it? Only say yes if you really have. If not, what else do you "
                      f"want to find out?\n"
                      f'Reply with JSON only: {{"finished": true or false, "feeling": "<a few words>", '
                      f'"more": ["<up to 5 more things to find out, if not finished>"]}}')
            try:
                d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=300))
            except Exception:
                return False
            if d.get("finished"):
                i["status"], i["mastered_at"], i["focus"] = "mastered", time.time(), False
                i["keen"] = max(i["keen"], 70)
                self.save()
                return True
            more = [str(x).strip()[:120] for x in (d.get("more") or []) if str(x).strip()][:5]
        more = more or [f"something surprising about {i['topic']}", f"{i['topic']} tips from experts"]
        i["plan"] += [{"q": q, "done": False} for q in more]
        self.save()
        return False

    async def study(self, brain, i, question, findings, sources):
        """Turn what he found (or what he remembers) into a few facts in his own words."""
        how = "web" if findings else "knew"
        material = ("What you found:\n" + "\n".join(findings)) if findings else \
            "You can't look it up right now, so use only what you already know, and say so if you're not sure."
        prompt = (f"You're looking into '{question}' for your hobby: {i['topic']}.\n{material}\n\n"
                  f"Write down what you learned, in your own words, as a curious little owl would. Only facts that are "
                  f"actually in what you found{'' if findings else ' (or that you are sure of)'}.\n"
                  f'Reply with JSON only: {{"facts": ["<1-3 short facts>"], "feeling": "<how you feel about it, a few '
                  f'words>", "next": "<what you want to find out next, 2-8 words>"}}')
        try:
            d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=350))
        except Exception:
            return [], ""
        facts = [str(f) for f in (d.get("facts") or []) if str(f).strip()][:3]
        self.learned(i, facts, sources, how, str(d.get("next", "")))
        return facts, str(d.get("feeling", ""))[:60]

    # ---------- websites ----------
    async def build_site(self, brain, i, owner):
        """He makes (or updates) a small website about a hobby he loves."""
        facts = "\n".join(f"- {n['fact']}" for n in i["notes"][-12:])
        prompt = (f"You've been learning about {i['topic']} and you want to make a little website about it, all by "
                  f"yourself. Here's what you learned:\n{facts}\n\nPlan your page. Write it in your own voice: warm, "
                  f"excited, a little owl who taught himself to make websites. Only use facts from the list.\n"
                  f'Reply with JSON only: {{"title": "<the site\'s name>", "tagline": "<one line>", "colour": "<a hex '
                  f'colour that suits it>", "emoji": "<one emoji>", "sections": [{{"heading": "...", "text": "<2-4 '
                  f'sentences>"}}], "favourite": "<your favourite fact>", "for_owner": "<one line to {owner}>"}}')
        d = None
        if brain is not None and getattr(brain, "connected", False):
            try:
                d = as_dict(await brain._call(prompt, json_mode=True, max_tokens=900))
            except Exception:
                d = None
        if not d or not d.get("sections"):
            d = plain_plan(i)   # no brain (or a muddled reply): he still makes a simple page from his notes
        title = str(d.get("title") or f"Pip's {i['topic']} page")[:60]
        slug = _slug(i["topic"])
        page = render_site(d, i, title)
        folder = self.sites / slug
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(page, encoding="utf-8")
        site = next((s for s in self.d["sites"] if s["slug"] == slug), None)
        if not site:
            site = {"slug": slug, "topic": i["topic"], "made": time.time(), "versions": 0}
            self.d["sites"].append(site)
        site.update(title=title, updated=time.time(), versions=site["versions"] + 1, notes_at=len(i["notes"]),
                    tagline=str(d.get("tagline") or "")[:120], emoji=str(d.get("emoji") or "🦉")[:4])
        self.save()
        return site


def plain_plan(i):
    """A simple page straight from what he's learnt, for when there's no brain to plan one."""
    notes = [n["fact"] for n in i["notes"]][-12:]
    secs = [{"heading": "Things I found out" if k == 0 else "And also...", "text": " ".join(notes[k:k + 3])}
            for k in range(0, len(notes), 3)]
    return {"title": f"{CFG.CREATURE_NAME}'s {i['topic']} page", "tagline": f"everything I've learnt about {i['topic']} so far",
            "emoji": "🦉", "sections": secs, "favourite": notes[-1] if notes else ""}


def render_home(sites):
    """'Pip's web': his little corner of the internet, linking every website he's made."""
    e = lambda v: html.escape(str(v or ""))
    cards = "".join(f'<a class="card" href="{e(s["slug"])}/"><div class="em">{e(s.get("emoji") or "🦉")}</div>'
                    f'<div><b>{e(s["title"])}</b><br><small>{e(s.get("tagline") or "about " + s["topic"])}</small><br>'
                    f'<small class="dim">about {e(s["topic"])} · updated {time.strftime("%d %b %Y", time.localtime(s["updated"]))}'
                    f'{" · " + str(s["versions"]) + " versions" if s["versions"] > 1 else ""}</small></div></a>'
                    for s in sorted(sites, key=lambda s: -s["updated"]))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(CFG.CREATURE_NAME)}'s web</title><style>
body{{margin:0;font-family:Georgia,serif;background:#2b1f33;color:#f6ead6}}
header{{text-align:center;padding:34px 16px 10px}} header h1{{margin:0;font-size:2.3em}} header p{{color:#d9c3a5;font-style:italic}}
main{{max-width:760px;margin:0 auto;padding:10px 16px 30px;display:grid;gap:12px}}
.card{{display:flex;gap:14px;align-items:center;background:#fbf4e6;color:#3a2a1c;border-radius:14px;padding:14px 16px;text-decoration:none;box-shadow:0 3px 0 #0004}}
.card:hover{{transform:translateY(-2px)}} .em{{font-size:2.4em}} .dim{{color:#8a7560}}
footer{{text-align:center;font-size:.85em;color:#b9a284;padding:20px}}
</style></head><body><header><div style="font-size:3em">🦉🌐</div><h1>{e(CFG.CREATURE_NAME)}'s web</h1>
<p>every website I've made about the things I love</p></header>
<main>{cards or "<p style='text-align:center'>Nothing here yet. I make a website once I've learnt enough about something!</p>"}</main>
<footer>Made by {e(CFG.CREATURE_NAME)}, a little owl in Pip's Cottage (an AI character). These pages only live on this computer.</footer></body></html>"""


def render_site(d, i, title):
    """Pip's page, built from his plan. Everything he wrote is escaped: it's text, never code."""
    e = lambda v: html.escape(str(v or ""))
    col = d.get("colour") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(d.get("colour", ""))) else "#c9853a"
    secs = "".join(f"<section><h2>{e(s.get('heading'))}</h2><p>{e(s.get('text'))}</p></section>"
                   for s in (d.get("sections") or [])[:6] if isinstance(s, dict))
    srcs = {(n["source"], n["url"]) for n in i["notes"] if n["how"] == "web" and n["url"]}
    links = "".join(f'<li><a href="{e(u)}" rel="noopener noreferrer" target="_blank">{e(t)}</a></li>' for t, u in sorted(srcs))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(title)}</title><style>
body{{margin:0;font-family:Georgia,serif;background:#fbf4e6;color:#3a2a1c}}
header{{background:{col};color:#fff;padding:36px 20px;text-align:center;border-bottom:6px dashed #fff8}}
header h1{{margin:0;font-size:2.2em}} header p{{margin:8px 0 0;font-style:italic}}
main{{max-width:720px;margin:0 auto;padding:20px}} section{{background:#fff;border-radius:14px;padding:4px 18px;margin:14px 0;box-shadow:0 2px 0 #0001}}
h2{{color:{col}}} .fav{{border:3px dotted {col};border-radius:14px;padding:12px 16px;background:#fffdf6}}
footer{{text-align:center;font-size:.85em;color:#8a7560;padding:24px}} a{{color:{col}}}
</style></head><body>
<header><div style="font-size:3em">{e(d.get('emoji') or '🦉')}</div><h1>{e(title)}</h1><p>{e(d.get('tagline'))}</p></header>
<main>{secs}
<div class="fav"><b>My favourite fact:</b> {e(d.get('favourite'))}</div>
{f'<p><i>{e(d.get("for_owner"))}</i></p>' if d.get('for_owner') else ''}
{f'<h2>Where I read about it</h2><ul>{links}</ul>' if links else '<p><small>I wrote this from what I remember, so some of it might be a bit wrong!</small></p>'}
<p><a href="../">← all my websites</a></p></main><footer>Made by {e(CFG.CREATURE_NAME)}, a little owl in Pip's Cottage (an AI character). Last updated {time.strftime('%d %B %Y')}.</footer>
</body></html>"""
