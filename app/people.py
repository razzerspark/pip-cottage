"""Pip's people book: everyone in your life that you've told him about.

Separate from his general notes so people never get pushed out by newer facts. Each person keeps who they
are to you and the things you've said about them. Stays on this PC, is never shared with pen pals or posted,
and you can read, fix or delete any of it in Pip's Life → People.
"""
import re
import time

from .memory import words

MAX_PEOPLE = 200
MAX_FACTS = 30

# "my sister Amy", "my dog's called Bear", "my friend, Sam", "my mum is Jo"
RELATIONS = (
    "mum|mom|mother|dad|father|parents?|sister|brother|sibling|son|daughter|kid|child|baby|wife|husband|partner|"
    "girlfriend|boyfriend|fiancee?|grandma|grandad|grandpa|grandmother|grandfather|nan|nana|gran|aunt|auntie|uncle|"
    "cousin|niece|nephew|friend|best friend|mate|flatmate|housemate|roommate|neighbou?r|boss|manager|colleague|"
    "coworker|teacher|tutor|dog|puppy|cat|kitten|rabbit|bunny|hamster|guinea pig|budgie|parrot|bird|fish|tortoise|"
    "turtle|snake|lizard|horse|pony|ferret|rat|mouse|pet"
)
NOT_NAMES = {"is", "was", "and", "but", "the", "a", "an", "he", "she", "they", "it", "has", "had", "just", "got",
             "who", "that", "said", "says", "lives", "likes", "loves", "came", "went", "and", "so", "too", "also",
             "called", "named", "really", "very", "always", "never", "my", "our", "your", "i", "you", "me", "we",
             "today", "yesterday", "tomorrow", "will", "would", "can", "could", "did", "does", "do", "not"}
_REL_RE = re.compile(
    rf"\b(?i:my|our)\s+(?i:little\s+|older\s+|younger\s+|big\s+|new\s+|old\s+|best\s+)?((?i:{RELATIONS}))(?:'s|s)?"
    rf"(?:\s*,\s*|\s+(?:is\s+)?(?:called|named)\s+|\s+)([A-Z][a-zA-Z'\-]{{1,20}})")


def _theirs(who):
    """'my sister' (as you typed it) or 'your sister' -> 'their sister', so Pip never thinks she's his."""
    return re.sub(r"^(my|your)\b", "their", who.strip(), flags=re.I)


def _key(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


class PeopleBook:
    def __init__(self, store):
        self.store = store
        self.path = store.dir / "people.json"
        d = store.read_json(self.path, {})
        self.people = d.get("people", []) if isinstance(d, dict) else []
        self.studied_upto = d.get("studied_upto", 0) if isinstance(d, dict) else 0

    def save(self):
        self.store.write_json(self.path, {"people": self.people, "studied_upto": self.studied_upto})

    # ---- finding people ----
    def find(self, name):
        k = _key(name)
        if not k:
            return None
        for p in self.people:
            if _key(p["name"]) == k or k in (_key(a) for a in p.get("aka", [])):
                return p
        return None

    def mentioned_in(self, text):
        """People whose name (or other name) comes up in this text."""
        t = " " + re.sub(r"[^a-z0-9' ]", " ", (text or "").lower()) + " "
        out = []
        for p in self.people:
            names = [p["name"]] + p.get("aka", [])
            if any(f" {n.lower()} " in t or f" {n.lower()}'s " in t for n in names if n):
                out.append(p)
        return out

    # ---- learning about people ----
    def learn(self, name, who="", facts=(), aka=(), source="chat"):
        name = (name or "").strip().strip(".,!?\"'")[:40]
        if not name or name.lower() in NOT_NAMES or len(name) < 2:
            return None
        p = self.find(name)
        if p is None:
            p = {"id": f"p{time.time():.0f}{len(self.people)}", "name": name[0].upper() + name[1:], "who": "",
                 "aka": [], "facts": [], "first": time.time(), "last": time.time(), "mentions": 0, "source": source}
            self.people.append(p)
        who = (who or "").strip()[:80]
        if who and (not p["who"] or len(who) > len(p["who"]) and p.get("source") != "owner_edit"):
            p["who"] = who
        for a in aka or ():
            a = (a or "").strip()[:40]
            if a and _key(a) != _key(p["name"]) and _key(a) not in (_key(x) for x in p["aka"]):
                p["aka"].append(a)
        have = [words(f) for f in p["facts"]]
        for f in facts or ():
            f = (f or "").strip()[:200]
            if f and words(f) not in have:
                p["facts"].append(f)
                have.append(words(f))
        p["facts"] = p["facts"][-MAX_FACTS:]
        p["last"] = time.time()
        p["mentions"] = p.get("mentions", 0) + 1
        if len(self.people) > MAX_PEOPLE:   # forget the least-talked-about, never someone you added yourself
            keep = sorted(self.people, key=lambda q: (q.get("source") == "owner_edit", q.get("mentions", 0), q["last"]))
            drop = keep[0]
            if drop.get("source") != "owner_edit":
                self.people.remove(drop)
        return p

    def notice(self, text):
        """Catch 'my sister Amy' straight away, without waiting for his brain."""
        found = []
        for rel, name in _REL_RE.findall(text or ""):
            if name.lower() in NOT_NAMES:
                continue
            rel = rel.lower()
            p = self.learn(name, who=f"your {rel}")
            if p:
                found.append(p)
        return found

    def merge(self, entries, owner):
        """Entries from his brain after a chat: [{"name", "who", "facts": [...], "aka": [...]}]."""
        n = 0
        for e in entries or []:
            if not isinstance(e, dict):
                continue
            name = str(e.get("name") or "").strip()
            if not name or _key(name) in (_key(owner), "you", "me", "pip"):
                continue
            facts = [str(f) for f in (e.get("facts") or []) if isinstance(f, (str, int, float))][:6]
            aka = [str(a) for a in (e.get("aka") or []) if isinstance(a, str)][:3]
            if self.learn(name, str(e.get("who") or ""), facts, aka):
                n += 1
        return n

    # ---- what goes into his prompts ----
    def roster(self, limit=40):
        """Everyone, one short line each, most talked-about first."""
        ps = sorted(self.people, key=lambda p: (p.get("mentions", 0), p["last"]), reverse=True)[:limit]
        return "\n".join(f"- {p['name']}" + (f" ({', '.join(p['aka'])})" if p.get("aka") else "")
                         + (f": {_theirs(p['who'])}" if p.get("who") else "") for p in ps)

    def details(self, text, limit=4):
        """Everything he knows about the people being talked about right now."""
        out = []
        for p in self.mentioned_in(text)[:limit]:
            if p["facts"]:
                out.append(f"{p['name']}" + (f" ({_theirs(p['who'])})" if p.get("who") else "") + ":\n"
                           + "\n".join(f"  - {f}" for f in p["facts"][-12:]))
        return "\n".join(out)

    def public(self):
        return sorted(self.people, key=lambda p: p["name"].lower())

    # ---- edits by you ----
    def edit(self, pid, name=None, who=None, facts=None):
        p = next((q for q in self.people if q["id"] == pid), None)
        if not p:
            return None
        if name is not None and name.strip():
            p["name"] = name.strip()[:40]
        if who is not None:
            p["who"] = who.strip()[:80]
        if facts is not None:
            p["facts"] = [f.strip()[:200] for f in facts if f and f.strip()][-MAX_FACTS:]
        p["source"] = "owner_edit"
        p["last"] = time.time()
        return p

    def delete(self, pid):
        before = len(self.people)
        self.people = [p for p in self.people if p["id"] != pid]
        return len(self.people) < before
