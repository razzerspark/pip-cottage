"""Spotting when the owner asks Pip to go somewhere or do something.

This doesn't rely on the brain: small models often forget to say what they'll do, so a plain
"go to the garden" or "watch some TV" is recognised here and he always does it.
"""
import re

# most specific first: "watch the bees" is the bees, not the TV
ACTIVITIES = [
    ("bees", r"\bbees?\b|\bbee ?hive|\bhive\b|honey ?bees?"),
    ("pond", r"\bkoi\b|\bpond\b|\bfish(es)?\b|\bdock\b|\bwaterfall\b"),
    ("stargaze", r"\bstars?\b|stargaz|constellation"),
    ("greenhouse", r"greenhouse"),
    ("campfire", r"camp ?fire|fire ?pit|bonfire|\bthe fire\b|marshmallow"),
    ("tend", r"vegetables?|\bveg(gies|gie)?\b|\btend\b|weeding|\bweeds?\b|harvest|\bcrops?\b|veg(etable)? ?(beds?|patch)|"
             r"water(ing)? the garden|garden beds?|tomatoes|carrots"),
    ("rake", r"\brak(e|ing)\b|\bleaves\b|leaf pile"),
    ("plant", r"plant(ing)? (some |the )?seeds|\bsow(ing)?\b|\bseeds\b"),
    ("flowers", r"\bflowers?\b|sunflowers?|lavender|smell the"),
    ("fridge", r"\bfridge\b"),
    ("wash", r"wash(ing)? ?up|\bdishes\b|\bthe sink\b|do the washing"),
    ("cocoa", r"\bcocoa\b|hot choc(olate)?"),
    ("coffee", r"\bcoffee\b|\bcuppa\b|\btea\b|\bkettle\b|espresso|\blatte\b"),
    ("dine", r"(dinner|lunch|breakfast|tea|supper|a meal|meal) at the table|\bthe table\b|sit down (for|and eat)|proper meal"),
    ("cook", r"\bcook(ing)?\b|\bbak(e|ing)\b|\bstove\b|\boven\b|make (some |yourself |us |me )?(food|dinner|lunch|breakfast|supper|soup|pancakes|something to eat)"),
    ("eat", r"\beat\b|\bsnack\b|food ?bowl|\bbowl\b|have (some |a )?(food|bite)|feed yourself|grab a bite"),
    ("gaze", r"\bwindow\b|look outside|look out\b"),
    ("water", r"water (the|your|ur) (plant|fern|houseplant)|\bplant\b|\bfern\b"),
    ("draw", r"\bdraw(ing)?\b|\bdoodle|\bsketch|\bpaint(ing)?\b"),
    ("listen", r"\brecords?\b|\bmusic\b|\bsongs?\b|\bvinyl\b|\btunes?\b|\blisten\b"),
    ("read", r"\bread(ing)?\b|\bbooks?\b"),
    ("watch", r"\btv\b|\btelly\b|television|\bshows?\b|\bepisodes?\b|\bcartoons?\b|watch something|\bwatch\b"),
    ("sleep", r"\bsleep\b|\bbed\b|\bnap\b|\bsnooze\b|\blie down\b|\bget some rest\b|\bkip\b"),
]
ROOMS = [
    ("garden", r"\bgarden\b|\boutside\b|\boutdoors\b|\bout back\b|\b(back ?)?yard\b|fresh air"),
    ("kitchen", r"\bkitchen\b"),
    ("living", r"living ?room|\blounge\b|sitting room|front room|\binside\b|\bindoors\b|\bback in\b"),
]
MOVE = r"\b(go|goes|going|head|pop|nip|run|hop|fly|walk|get|come|move|visit|step|wander|potter|hang out|chill)\b"
CUE = (r"^(please|ok(ay)?|hey|now|right|go on|alright|so|and|then|maybe)?[ ,!]*"
       r"(go|head|pop|nip|run|hop|fly|walk|get|come|move|visit|make|put|have|watch|read|cook|draw|sleep|eat|water|tend|"
       r"look|sit|check|feed|listen|play|smell|wash|do|brew|bake|grab|take|turn|start|time|lie|weed|harvest|paint)\b"
       r"|\b(can|could|would|will|wanna|want to) (you|u|ya)\b|\bdo you want to\b|\bshall we\b|\bfancy\b"
       r"|\b(please|plz|pls|let'?s|lets|why not|you should|i want you to|go and|go to|go for|time (to|for)|"
       r"how about you|maybe you could|you could|try)\b")
NOT = r"\b(don'?t|do not|stop|never|no more|not now|did you|have you|were you|was it|you went|you were|i went|i watched|i read)\b"


def parse(text, name="", view=None):
    """Returns an action ("cook", "watch"...) or "visit:<room>" if this asks him to do something, else None."""
    t = " " + text.lower().strip() + " "
    t = re.sub(r"[’`]", "'", t)
    if name:
        t = re.sub(r"\b" + re.escape(name.lower()) + r"\b[,:!]?", " ", t)
    t = re.sub(r"why don'?t you", "you should", t)
    t = re.sub(r"\s+", " ", t).strip()
    if not t or re.search(NOT, t):
        return None
    cue = re.search(CUE, t)
    for action, rx in ACTIVITIES:
        if re.search(rx, t) and (cue or re.search(MOVE, t)):
            if action == "water" and re.search(r"\bgarden\b|\bplants\b", t):
                action = "tend"
            return action
    if re.search(MOVE, t):
        for room, rx in ROOMS:
            if re.search(rx, t):
                return f"visit:{room}"
        if view and re.search(r"\bcome (here|over|in|see|back)\b|\bover here\b|\bin here\b|\bout here\b", t):
            return f"visit:{view}"
    return None


MAKE = (r"\b(make|build|craft|knit|sew|carve|whittle|create|invent|design|weave|sculpt)\b"
        r"(?: (?:me|us|yourself|him|her|them|myself))?(?: (?:a|an|some|another|the|your own|my|something like))*"
        r"(?: (.+))?")
FOODISH = r"\b(food|dinner|lunch|breakfast|supper|soup|pancakes?|toast|cake|crumble|omelette|porridge|meal|snack|" \
          r"coffee|tea|cocoa|hot choc|drink|cuppa|bread|cookies?|pie|mess|noise|sense|friends?|mistake|sure|time)\b"


def make_wish(text, name=""):
    """'make me a little boat' -> 'little boat'; 'make something' -> ''; not a making request -> None."""
    t = re.sub(r"[’`]", "'", " " + text.lower().strip() + " ")
    if name:
        t = re.sub(r"\b" + re.escape(name.lower()) + r"\b[,:!]?", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" ?!.")
    if not t or re.search(NOT, t) or re.search(FOODISH, t):
        return None
    m = re.search(MAKE, t)
    if not m or not (re.search(CUE, t) or m.start() == 0):
        return None
    wish = (m.group(2) or "").strip(" ?!.,")
    wish = re.sub(r"^(something|anything|a thing|stuff)\b.*", "", wish).strip()
    wish = re.sub(r"\s*\b(for (me|us)|please|pls|plz)\b\s*", " ", wish).strip(" ,")
    return wish[:80]


LEARN = r"\b(look (in)?to|look up|research|read up (on|about)|learn (about|more about)|find out (about|more about)|" \
        r"get into|study)\b\s+(?P<topic>.+)"


def learn_wish(text, name=""):
    """'can you look into warhammer for me?' -> 'warhammer'; 'look into that' -> '' (topic from the chat);
    not a request to look into something -> None."""
    t = re.sub(r"[’`]", "'", " " + text.lower().strip() + " ")
    if name:
        t = re.sub(r"\b" + re.escape(name.lower()) + r"\b[,:!]?", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" ?!.")
    if not t or re.search(NOT, t):
        return None
    m = re.search(LEARN, t)
    if not m or not (re.search(CUE, t) or m.start() == 0):
        return None
    topic = re.sub(r"\s*\b(for (me|us)|please|pls|plz|a bit|some more|more|later|sometime|today)\b\s*", " ", m.group("topic"))
    topic = re.sub(r"^(the|a|an|some|about)\s+", "", topic.strip(" ,?!.")).strip()
    if topic.startswith(("my ", "our ", "your ")):
        return None
    if topic in ("it", "that", "this", "them", "things", "stuff", ""):
        # "I love warhammer, can you look into it?": the thing they just named
        m2 = re.search(r"\b(love|like|into|enjoy|obsessed with|playing|watching|reading)\s+(?:the |a |an )?([a-z0-9' -]{3,40}?)(?:[,.!?]| and | but | so | can | could |$)", t[:m.start()])
        return m2.group(2).strip() if m2 else ""      # "": he'll work out what you meant from the chat
    return topic[:60]
