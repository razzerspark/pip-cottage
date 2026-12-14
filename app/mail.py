"""Pip's mailbox: letters from his friends (an invented cast, plus anyone you add), and letters between you and Pip.

Every letter here is fiction inside Pip's world. Characters you add are only ever built from what you type
about them in Settings, never from your chats, and you can change or remove them at any time.
"""
import random
import time
import uuid

DEFAULT_CAST = [
    {"id": "grandma", "name": "Grandma Owl", "portrait": "portrait_grandma_owl.png", "where": "her cottage on the next hill",
     "who": "Pip's grandma. Knits, worries about whether he's eating properly, and always sends too much cake.",
     "voice": "warm, fussy, loving; mentions her knitting, her garden and her bad knee; signs off 'Love, Grandma xx'"},
    {"id": "bramble", "name": "Mr Bramble", "portrait": "portrait_neighbour_hedgehog.png", "where": "the house next door",
     "who": "The hedgehog next door. Grumbles about Pip's weeds but secretly leaves him seeds and advice.",
     "voice": "gruff, dry, secretly kind; short sentences; complains about slugs and the weather; signs off 'Bramble'"},
    {"id": "wren", "name": "Cousin Wren", "portrait": "portrait_cousin_traveller.png", "where": "somewhere new every time",
     "who": "Pip's cousin, always travelling with a backpack and scarf. Sends postcards from places Pip has never heard of.",
     "voice": "excited, breathless, adventurous; describes one vivid place; signs off 'Wren x'", "postcards": True},
    {"id": "fenwick", "name": "Fenwick", "portrait": "portrait_penpal_frog.png", "where": "a pond far away",
     "who": "Pip's pen pal, a cheerful frog. Writes long, happy letters about absolutely nothing.",
     "voice": "cheerful, rambling, easily delighted by tiny things; asks Pip questions; signs off 'Your friend, Fenwick'"},
]

FALLBACK = {
    "grandma": ["Dear Pip,\n\nI hope you're eating properly. I've started knitting you a scarf, though the cat keeps stealing the wool. "
                "The {season} here is lovely, but my knee knows when rain is coming. Write soon and tell me everything.\n\nLove, Grandma xx",
                "My dear Pip,\n\nI baked far too many seed cakes again, so I'm thinking of you. Are you keeping warm? "
                "Don't stay up too late with your books.\n\nLove, Grandma xx"],
    "bramble": ["Pip,\n\nYour weeds are coming over the fence again. I've left some seeds by the gate. Don't drown them.\n\nBramble",
                "Pip,\n\nSlugs ate my lettuces. All of them. If you see a fat slug, it's mine and it owes me. "
                "Enjoy the {season}, I suppose.\n\nBramble"],
    "wren": ["Pip!!\n\nYou would not BELIEVE where I am. There's a market that only opens at midnight and sells nothing "
             "but lanterns. I bought you one, it's in my bag, it might be a bit squashed by the time I visit.\n\nWren x",
             "Pip!\n\nGreetings from the top of a very windy hill. I can see three lakes and a castle and possibly a goat. "
             "Wish you were here (holding my hat).\n\nWren x"],
    "fenwick": ["Dear Pip,\n\nToday a dragonfly landed on my lily pad and stayed for nearly a whole minute. I've been happy about "
                "it all day. What's the best thing that happened to you this week?\n\nYour friend, Fenwick",
                "Dear Pip,\n\nI counted the raindrops on my window this morning and lost count at forty-one, which I think is a "
                "record. How is your garden in the {season}?\n\nYour friend, Fenwick"],
    "_friend": ["Dear Pip,\n\nJust a quick note to say hello and that I've been thinking of you. Hope the {season} is treating "
                "you well.\n\n{name}"],
}
PLACES = ["seaside", "mountains", "city", "snowy_village"]


class Mailbox:
    def __init__(self, path, store):
        self.path, self.store = path, store
        self.d = store.read_json(path, None) or {"cast": [dict(c) for c in DEFAULT_CAST], "letters": [],
                                                 "next_delivery": time.time() + random.uniform(3, 30) * 3600,
                                                 "season_greeted": ""}

    def save(self):
        self.store.write_json(self.path, self.d)

    # ---- the cast ----
    def cast(self):
        return self.d["cast"]

    def who(self, cid):
        return next((c for c in self.d["cast"] if c["id"] == cid), None)

    def add_friend(self, name, who, details):
        c = {"id": "f-" + uuid.uuid4().hex[:6], "name": name.strip()[:30], "who": who.strip()[:120],
             "details": details.strip()[:400], "portrait": "", "where": "", "added_by_you": True,
             "voice": "friendly and natural"}
        self.d["cast"].append(c)
        self.save()
        return c

    def update_friend(self, cid, name=None, who=None, details=None):
        c = self.who(cid)
        if not c or not c.get("added_by_you"):
            return None
        if name is not None:
            c["name"] = name.strip()[:30] or c["name"]
        if who is not None:
            c["who"] = who.strip()[:120]
        if details is not None:
            c["details"] = details.strip()[:400]
        self.save()
        return c

    def remove_friend(self, cid):
        c = self.who(cid)
        if not c or not c.get("added_by_you"):
            return False
        self.d["cast"] = [x for x in self.d["cast"] if x["id"] != cid]
        self.d["letters"] = [l for l in self.d["letters"] if l.get("from") != cid]   # their letters go too
        self.save()
        return True

    # ---- letters ----
    def add(self, sender, to, body, kind="letter", place=None, sender_name=None):
        c = self.who(sender)
        letter = {"id": uuid.uuid4().hex[:8], "t": time.time(), "from": sender, "to": to, "kind": kind,
                  "from_name": sender_name or (c["name"] if c else sender), "body": body.strip()[:2000],
                  "place": place, "read_by_pip": to != "pip", "read_by_owner": False, "reaction": ""}
        self.d["letters"].append(letter)
        self.d["letters"] = self.d["letters"][-300:]
        self.save()
        return letter

    def unread_for_pip(self):
        return [l for l in self.d["letters"] if l["to"] == "pip" and not l["read_by_pip"]]

    def unread_for_owner(self):
        return [l for l in self.d["letters"] if not l["read_by_owner"]]

    def due(self, now):
        return now >= self.d.get("next_delivery", 0)

    def schedule_next(self, now):
        """Truly random, like real post: usually a few days, sometimes the next day, sometimes over a week.
        Never more than one a day."""
        days = min(10.0, 1.0 + random.expovariate(1 / 2.5))
        self.d["next_delivery"] = now + days * 86400 + random.uniform(-3, 3) * 3600
        self.save()

    def pick_sender(self):
        recent = [l["from"] for l in self.d["letters"][-3:]]
        pool = [c for c in self.d["cast"] if c["id"] not in recent] or self.d["cast"]
        return random.choice(pool)

    def history_with(self, cid, n=3):
        return [l for l in self.d["letters"] if l["from"] == cid or (l["from"] == "pip" and l.get("to") == cid)][-n:]

    def people(self):
        """Who's who in Pip's life, for his own head: everyone he knows, plus the gist of their latest letter."""
        lines = []
        for c in self.d["cast"]:
            line = f"- {c['name']}: {c['who']}"
            if c.get("where"):
                line += f" (Where: {c['where']}.)"
            if c.get("details"):
                line += f" {c['details']}"
            last = next((l for l in reversed(self.d["letters"]) if l["from"] == c["id"]), None)
            if last:
                gist = " ".join(last["body"].split())[:160]
                line += f" Their latest letter said: \"{gist}...\""
            lines.append(line)
        return "\n".join(lines)

    def public(self):
        return {"letters": list(reversed(self.d["letters"][-80:])), "cast": self.d["cast"],
                "unread_pip": len(self.unread_for_pip()), "unread_owner": len(self.unread_for_owner())}


def fallback_letter(c, season):
    pool = FALLBACK.get(c["id"]) or FALLBACK["_friend"]
    return random.choice(pool).format(season=season, name=c["name"])
