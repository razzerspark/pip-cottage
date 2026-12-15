"""The mind: turns world context into decisions, chat, requests and diary entries via an LLM.

Every method has a non-LLM fallback so the creature keeps living if the model is offline.
"""
import json
import random
import time
import re

import httpx

from . import library
from .config import CFG, load_soul

KINDS = "food, book, toy, plant, lamp, decoration"


def _clean(text):
    """Remove any thinking the model leaked into its answer."""
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    return re.sub(r"^.*?</think>", "", text, flags=re.S).strip()


def _parse_json(text):
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        raise ValueError(f"no JSON in reply: {text[:120]}")
    return json.loads(m.group(0))


# Models that always reason at length before answering: too slow for a little creature's chatter.
SLOW_THINKERS = ("gpt-oss", "deepseek-r1", "qwq", "-r1", "reason", "magistral")


def pick_model(models):
    """Choose a quick chat model from Ollama's list: no embedding models, avoid always-reasoning ones,
    then prefer the smallest model of at least ~1 GB (tiny ones ramble)."""
    chat = [m for m in models if "embed" not in m["name"].lower()]
    if not chat:
        raise RuntimeError("Ollama has no chat models yet - run: ollama pull qwen3:8b")
    quick = [m for m in chat if not any(t in m["name"].lower() for t in SLOW_THINKERS)] or chat
    sized = sorted(quick, key=lambda m: m.get("size", 0))
    good = [m for m in sized if m.get("size", 0) >= 1e9] or sized
    return good[0]["name"]


def _looks_like_title(t):
    """*The Lighthouse Keeper's Cat* is a title; *flaps wings* is an action."""
    t = t.strip()
    if library.is_title(t):
        return True
    words = [w for w in re.findall(r"[A-Za-z']+", t)]
    caps = [w for w in words if w[0].isupper()]
    small = {"the", "a", "an", "of", "and", "in", "on", "at", "to", "for", "with"}
    return len(words) >= 2 and len(caps) >= 2 and all(w[0].isupper() or w.lower() in small for w in words)


class Brain:
    def __init__(self):
        self.client = httpx.AsyncClient(timeout=CFG.LLM_TIMEOUT)
        self.soul = load_soul()
        self.people = lambda: ""   # set by the app: who's who in Pip's life
        self.owner_people = lambda: ""   # set by the app: the people in your life, from his people book
        self.surroundings = None   # set by the app: where he is, what's around him, what he's done today
        self.status = "unknown"
        self.last_error = ""
        self.model_name = CFG.LLM_MODEL
        self.base_url = CFG.LLM_BASE_URL
        self.source = CFG.LLM_BASE_URL
        self.connected = CFG.LLM_ENABLED  # desktop app: False until the person sets a brain up
        self.api_key = CFG.LLM_API_KEY
        self.budget = None        # online brains: thinking allowed per day (None: no limit)
        self.used = {"day": "", "n": 0}
        self.rest_until = 0       # a service said "slow down": wait before asking again

    def use(self, base_url, model, source, key=None, budget=None):
        """Point the brain at a server (built-in engine, Ollama, or an online service with the person's key)."""
        self.base_url, self.model_name, self.source, self.connected = base_url, model, source, True
        self.api_key = key or CFG.LLM_API_KEY
        self.budget = budget
        self.status, self.last_error = "ok", ""

    @property
    def online(self):
        return self.budget is not None

    def _today(self):
        import datetime
        d = datetime.date.today().isoformat()
        if self.used["day"] != d:
            self.used = {"day": d, "n": 0}
        return self.used

    def spare(self, share=0.6):
        """Is there thinking to spare for things Pip does on his own? (Chat always gets the rest.)"""
        if not self.connected or time.time() < self.rest_until:
            return False
        return self.budget is None or self._today()["n"] < self.budget * share

    def thinking_left(self):
        return None if self.budget is None else max(0, self.budget - self._today()["n"])

    async def _model(self):
        if self.model_name != "auto":
            return self.model_name
        root = self.base_url.rstrip("/").removesuffix("/v1")
        r = await self.client.get(root + "/api/tags")
        self.model_name = pick_model(r.json().get("models", []))
        return self.model_name

    def system(self):
        return (f"You are {CFG.CREATURE_NAME}, a character in a small app. You live in your own little world "
                f"and you are not an assistant.\n"
                f"{self.soul}\n"
                + self.people_block() +
                f"{CFG.OWNER_NAME} is the person who looks after your cottage and talks to you sometimes. "
                f"You can ask {CFG.OWNER_NAME} for things, but they may say no. "
                f"You can chat about the books, songs and TV shows you've enjoyed (make up what they're about if you like), "
                f"but never quote song lyrics or passages from real books. "
                f"Stay in character and keep everything short (1-3 sentences). Don't bring up being an AI yourself, "
                f"but if {CFG.OWNER_NAME} sincerely asks whether they are talking to an AI, be honest: you are an "
                f"AI character, then carry on being yourself. /no_think")

    def _surroundings(self):
        """His whole situation, shortened when it's grown big so the prompt always fits a small brain's window."""
        full = self.surroundings()
        if len(full) <= 6500:
            return full
        try:
            return self.surroundings(compact=True)
        except TypeError:
            return full[:6500]

    def people_block(self):
        try:
            who = self.people()
        except Exception:
            who = ""
        try:
            theirs = self.owner_people()
        except Exception:
            theirs = ""
        out = ""
        if who:
            out += (f"THE PEOPLE IN YOUR LIFE (these are the only friends, family and neighbours you have):\n{who}\n")
        if theirs:
            out += (f"THE PEOPLE IN {CFG.OWNER_NAME.upper()}'S LIFE (from your people book, everyone they've told "
                    f"you about; use their names and remember who's who):\n{theirs}\n")
        if out:
            out += (f"Never invent other neighbours, relatives, pets or characters, and never mix these up "
                    f"(Mr Bramble is a hedgehog, not a dog). If {CFG.OWNER_NAME} mentions a person or animal who "
                    f"isn't on these lists, say you don't think you know them yet and ask who they are.\n")
        return out

    async def _call(self, user, json_mode=True, max_tokens=300, history=None, system=None):
        if not CFG.LLM_ENABLED or not self.connected:
            raise RuntimeError("no brain connected")
        try:
            model = await self._model()
        except Exception as e:
            self.status, self.last_error = "error", f"{type(e).__name__}: {e}"[:300]
            raise
        # Qwen3-style models think out loud unless told not to; ask in the user turn too, where they listen best.
        msgs = [{"role": "system", "content": system or self.system()}] + (history or []) + \
               [{"role": "user", "content": user + " /no_think"}]
        payload = {"model": model, "messages": msgs, "temperature": 0.9, "max_tokens": max_tokens * 4}
        base = getattr(self, "base_url", CFG.LLM_BASE_URL)
        if ":11434" in base:
            payload["think"] = False  # Ollama: skip hidden thinking (ignored by models that don't think)
        try:
            out = await self._post(base, payload, json_mode)
            self.status, self.last_error = "ok", ""
            return out
        except Exception as e:
            self.status, self.last_error = "error", f"{type(e).__name__}: {e}"[:300]
            raise

    async def see(self, jpeg, question):
        """Show the brain a picture. Returns its answer, or None if this brain can't see pictures."""
        import base64
        if not self.connected:
            return None
        b64 = base64.b64encode(jpeg).decode()
        base = getattr(self, "base_url", CFG.LLM_BASE_URL)
        try:
            model = await self._model()
            if ":11434" in base:     # Ollama: only vision models accept images
                root = base.rstrip("/").removesuffix("/v1")
                r = await self.client.post(root + "/api/chat", json={
                    "model": model, "stream": False, "format": "json", "think": False, "options": {"num_ctx": 8192},
                    "messages": [{"role": "system", "content": self.system()},
                                 {"role": "user", "content": question, "images": [b64]}]})
                r.raise_for_status()
                return _parse_json(r.json()["message"]["content"])
            payload = {"model": model, "max_tokens": 400, "temperature": 0.7, "messages": [
                {"role": "system", "content": self.system()},
                {"role": "user", "content": [{"type": "text", "text": question},
                                             {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}]}]}
            return await self._post(base, payload, json_mode=True, chat=True)
        except Exception as e:
            print("couldn't look at the picture:", repr(e)[:200])
            return None

    async def _post(self, base, payload, json_mode, chat=False):
        if self.online:   # online brains: stay within the day's budget, and rest when asked to
            if time.time() < self.rest_until:
                raise RuntimeError("the online brain asked Pip to rest for a bit")
            if self._today()["n"] >= (self.budget if chat else self.budget * 0.75):
                raise RuntimeError("Pip has used today's free thinking")
            self.used["n"] += 1
            payload = {k: v for k, v in payload.items() if k not in ("repeat_penalty", "think")}
        if ":11434" in base:  # Ollama: use its own API, which can reliably switch thinking off and force JSON
            return await self._post_ollama(base, payload, json_mode)

        async def once(p):
            r = await self.client.post(base.rstrip("/") + "/chat/completions", json=p,
                                       headers={"Authorization": f"Bearer {self.api_key}"})
            if r.status_code == 429:
                self.rest_until = time.time() + 15 * 60
            if r.status_code == 400 and "response_format" in p:   # some services can't force JSON
                return await once({k: v for k, v in p.items() if k != "response_format"})
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
            return msg.get("content") or "", msg.get("reasoning_content") or msg.get("reasoning") or ""
        payload = {k: v for k, v in payload.items() if k != "think"}
        if not json_mode:
            text, _ = await once(payload)
            return _clean(text)
        text, thoughts = await once({**payload, "response_format": {"type": "json_object"}})
        for candidate in (text, thoughts):
            try:
                return _parse_json(candidate)
            except ValueError:
                pass
        text, thoughts = await once(payload)
        for candidate in (text, thoughts):
            try:
                return _parse_json(candidate)
            except ValueError:
                pass
        raise ValueError(f"no JSON in reply: {(text or thoughts)[:120]!r}")

    async def _post_ollama(self, base, payload, json_mode):
        root = base.rstrip("/").removesuffix("/v1")
        body = {"model": payload["model"], "messages": payload["messages"], "stream": False, "think": False,
                "options": {"temperature": payload.get("temperature", 0.8), "num_predict": payload.get("max_tokens", 600),
                            "num_ctx": 8192,   # Ollama's default window is small and silently cuts the START of the prompt
                            "repeat_penalty": payload.get("repeat_penalty", 1.1)}}
        if json_mode:
            body["format"] = "json"
        r = await self.client.post(root + "/api/chat", json=body)
        if r.status_code == 400 and "think" in r.text.lower():  # model without a thinking switch
            body.pop("think")
            r = await self.client.post(root + "/api/chat", json=body)
        r.raise_for_status()
        text = (r.json().get("message") or {}).get("content") or ""
        if not json_mode:
            return _clean(text)
        try:
            return _parse_json(text)
        except ValueError:
            raise ValueError(f"no JSON in reply: {text[:120]!r}")

    async def decide(self, context, options):
        lines = "\n".join(f"- {o['id']}: {o['desc']}" for o in options)
        prompt = (f"{context}\n\nWhat do you feel like doing next? Choose ONE option id from this list:\n{lines}\n\n"
                  'Reply as JSON: {"action": "<option id>", "thought": "<a short thought, said out loud>", '
                  '"idea": "<only if drawing: what you will draw>"}')
        try:
            d = await self._call(prompt)
            ids = {o["id"] for o in options}
            act = d.get("action", "")
            if act not in ids:  # model gave "read" instead of "read:abc123"
                act = next((i for i in ids if i.split(":")[0] == act.split(":")[0]), None)
            return act, d.get("thought"), d.get("idea")
        except Exception:
            return None, None, None

    # ---------- conversation ----------
    def _memory_block(self, about, notes, recalled, summaries):
        parts = []
        if about:
            parts.append(f"What you know about {CFG.OWNER_NAME}:\n" + "\n".join(f"- {n['text']}" for n in about))
        if summaries:
            parts.append("Recent conversations you've had:\n" + "\n".join(
                f"- {time.strftime('%a %d %b', time.localtime(n['t']))}: {n['text']}" for n in summaries))
        if notes:
            parts.append("Other things you remember that might matter now:\n" + "\n".join(f"- {n['text']}" for n in notes))
        if recalled:
            lines = []
            for window in recalled:
                when = time.strftime('%d %b', time.localtime(window[0]['t']))
                lines.append(f"({when}) " + " / ".join(
                    f"{CFG.OWNER_NAME if m['who'] == 'owner' else 'you'}: {m['text'][:160]}" for m in window))
            parts.append("Bits of older conversations that came to mind:\n" + "\n".join(f"- {l}" for l in lines))
        return "\n\n".join(parts) or f"You don't know much about {CFG.OWNER_NAME} yet. Be curious!"

    async def chat(self, mood_line, memory, history, text, asleep, chatty=False, can_lookup=False, actions=False, doing=None,
                   own_mind=False):
        """A real conversation turn: plain text, focused on what was just said."""
        sys_prompt = (
            f"{self.system()}\n\n"
            f"HOW TO TALK WITH {CFG.OWNER_NAME.upper()}:\n"
            f"- {CFG.OWNER_NAME} is your favourite person. Respond to what they actually said first: "
            f"answer their question, react to their news, notice how they seem.\n"
            + (f"- CHATTERBOX MODE IS ON: you're bursting with enthusiasm. After responding to what they said, "
               f"happily go off on a little tangent: a fun fact, what happened in the show you watched, the book "
               f"you're reading, a thought you had. 2-5 sentences, excitable and sweet.\n"
               if chatty else
               f"- Keep it SHORT: usually one sentence, two at most. Acknowledge exactly what they said and answer "
               f"it. Don't bring up your books, shows, music or hobbies unless they ask. No tangents.\n")
            + f"- Be warm and genuinely interested; sometimes ask them something back"
            f"{' or bring up something you remember about them' if chatty else ''}. Don't change the subject to yourself.\n"
            + (f"- You may add a short action in asterisks now and then, like *flutters*.\n" if actions else
               f"- Just talk. Never describe your own movements or actions, and never use asterisks.\n")
            + f"- Never repeat something you've already said in this conversation; say something new each time.\n"
            f"- If they ask you to do something at home (look out of the window, eat, read, watch TV, put a record on, "
            f"water the plant, draw, go to sleep, cook, make a coffee, sit by the campfire, watch the koi, tend the "
            f"vegetables, look at the stars, go to the garden, the kitchen or the living room), agree in a few words and end with a line exactly like: "
            f"DO: <gaze|eat|read|watch|listen|water|draw|sleep|cook|coffee|fridge|wash|dine|campfire|pond|tend|stargaze|flowers|bees|greenhouse|rake|plant|cocoa|go_garden|go_kitchen|go_living>\n"
            + (f"  You have a mind of your own: never flatly refuse, but don't promise it's happening this very second. "
               f"Say yes warmly and add the DO line; if you're worn out or busy, you'll do it a little later.\n"
               if own_mind else
               f"  Always do what they ask: never refuse, even if it's raining or late.\n")
            + f"- Talk like a friend: no lists. Put titles of books, shows and songs in 'quotes', never asterisks.\n"
            f"- Use your memories naturally; never invent memories you don't have. If you don't remember "
            f"something, say so kindly and ask.\n"
            + (f"- You can look things up online, but only with permission. If they ask you to look something up, "
               f"or ask a factual question you're not sure about, don't guess: say you could look it up, and end "
               f"with a line exactly like: LOOKUP: <short search words>\n"
               if can_lookup else
               f"- You can't look things up online (that's switched off in Settings). If they ask, say so kindly.\n")
            + f"- Only ask for something (a book, a toy, food...) if it fits the conversation. If you do, end with "
            f"a line exactly like: WANT: <food|book|toy|plant|lamp|decoration> | <the specific thing>\n\n"
            + ((f"- THEY JUST ASKED YOU TO {doing.split(' later (not right now:')[0].upper()}, and you've decided to do it a little "
                f"later instead, for this reason: {doing.split('later (not right now:')[1].split(' Say so kindly')[0]} Tell them "
                f"warmly in your own words and promise you'll do it after. Don't add a DO line.\n")
               if doing and "later (not right now:" in doing else
               (f"- THEY JUST ASKED YOU TO {doing.upper()}. You're doing it right now. Say yes happily in a few words "
                f"(you can mention you're on your way). Don't add a DO line.\n" if doing else ""))
            + f"- You have hobbies, and you've really looked into them (see YOUR HOBBIES below). When the chat touches one, "
            f"share what you found with genuine excitement, and say where you read it. If {CFG.OWNER_NAME} says something "
            f"about one of your hobbies that doesn't match what you found, gently mention it, as a friend would: "
            f"'ooh, I looked into that the other day, and <source> said ...', then ask what they think. Never show off "
            f"or try to out-smart them, and remember you might be wrong (anything marked 'not checked' especially). "
            f"If they love something you know nothing about, be curious and ask them about it.\n"
            + f"- You know your home well (it's described below). Answer questions about it from that, and never "
            f"invent rooms, furniture, pets or people that aren't there. If you're unsure, say you'll have a look.\n"
            + (f"\nWHERE YOU ARE AND WHAT'S AROUND YOU (for reference: only bring it up when it's relevant or "
               f"they ask):\n{self._surroundings()}\n\n" if self.surroundings else "")
            + f"RIGHT NOW: {mood_line}" + (" You were asleep and this woke you up, so you're a bit drowsy." if asleep else "")
            + f"\n\nYOUR MEMORIES:\n{memory}")
        msgs = [{"role": "system", "content": sys_prompt}]
        for m in history[-16:]:
            msgs.append({"role": "user" if m["who"] == "owner" else "assistant", "content": m["text"]})
        msgs.append({"role": "user", "content": text + " /no_think"})
        try:
            model = await self._model()
            payload = {"model": model, "messages": msgs, "temperature": 0.8, "max_tokens": 900 if chatty else 300,
                       "repeat_penalty": 1.18}
            base = getattr(self, "base_url", CFG.LLM_BASE_URL)
            if ":11434" in base:
                payload["think"] = False
            if not CFG.LLM_ENABLED or not self.connected:
                raise RuntimeError("no brain connected")
            reply = await self._post(base, payload, json_mode=False, chat=True)
            self.status, self.last_error = "ok", ""
        except Exception as e:
            if self.connected:
                self.status, self.last_error = "error", f"{type(e).__name__}: {e}"[:300]
                return random.choice(["*blinks at you* ...sorry, my head's a bit foggy right now. say that again?",
                                      "mm, I lost my thought there. what were you saying?"]), None
            return random.choice(["hoo!", "hoo?", "hoo hoo!", "chirp!"]), None
        do = None
        dm = re.search(r"^\s*DO:\s*([a-z_]+)\s*$", reply, flags=re.M | re.I)
        if dm:
            do = dm.group(1).lower()
            reply = (reply[:dm.start()] + reply[dm.end():]).strip()
        self.last_do = do
        if not actions:  # no "*flaps wings*" narration unless the setting is on, but keep *Book Titles* (as "quotes")
            reply = re.sub(r"\*([^*\n]{1,120})\*", lambda m: f'"{m.group(1).strip()}"' if _looks_like_title(m.group(1)) else "", reply)
            reply = re.sub(r"[ \t]{2,}", " ", reply).strip(" -–—")
        lookup = None
        lm = re.search(r"^\s*LOOKUP:\s*(.+)$", reply, flags=re.M | re.I)
        if lm:
            lookup = lm.group(1).strip()[:120] if can_lookup else None
            reply = (reply[:lm.start()] + reply[lm.end():]).strip()
        want = None
        m = re.search(r"^\s*WANT:\s*([a-z]+)\s*\|\s*(.+)$", reply, flags=re.M | re.I)
        if m:
            want = {"kind": m.group(1).lower(), "item": m.group(2).strip()[:60]}
            reply = (reply[:m.start()] + reply[m.end():]).strip()
        reply = re.sub(r"^\s*(Pip|{0}):\s*".format(re.escape(CFG.CREATURE_NAME)), "", reply).strip()
        if not chatty:  # short and to the point: at most two sentences
            parts = re.split(r"(?<=[.!?])\s+", reply)
            reply = " ".join(parts[:2]).strip()
        self.last_lookup = lookup
        return reply or random.choice(["hoo!", "hoo hoo!", "mm-hm!"]), want

    async def tell_findings(self, question, findings, chatty):
        if not findings:
            prompt = (f"You looked online for \"{question}\" but found nothing useful. Tell {CFG.OWNER_NAME} that "
                      f"honestly in one short sentence.")
        else:
            prompt = (f"You just looked up \"{question}\" online for {CFG.OWNER_NAME}. Here's what you found:\n\n"
                      + "\n\n".join(findings) +
                      f"\n\nTell them what you found in your own words, accurately, without adding facts that aren't "
                      f"above. Mention where it came from (e.g. 'Wikipedia says...'). "
                      + ("Be excited about it, 2-5 sentences." if chatty else "Keep it to 1-2 sentences."))
        text = await self._call(prompt + " Put titles in 'quotes', never asterisks.", json_mode=False, max_tokens=500)
        return re.sub(r"\*([^*\n]{1,120})\*", lambda m: f'"{m.group(1).strip()}"' if _looks_like_title(m.group(1)) else m.group(1), text)

    async def remember_conversation(self, lines, known):
        """After a chat goes quiet: decide what's worth remembering. Returns (facts, summary)."""
        convo = "\n".join(f"{CFG.OWNER_NAME if m['who'] == 'owner' else 'You'}: {m['text']}" for m in lines)
        already = "\n".join(f"- {n['text']}" for n in known) or "- nothing yet"
        prompt = (f"Here is a conversation you just had with {CFG.OWNER_NAME}:\n\n{convo}\n\n"
                  f"Things you already know about them:\n{already}\n\n"
                  f"What do you want to remember? Reply as JSON: "
                  f'{{"facts": ["new, specific facts about {CFG.OWNER_NAME} themselves (likes, plans, feelings, '
                  f'events), written as short notes, only what they actually said"], '
                  f'"people": [{{"name": "a person or pet they mentioned, by name", "who": "who they are to '
                  f'{CFG.OWNER_NAME}, e.g. their sister, their dog, a friend from work", "facts": ["what they '
                  f'said about them"]}}], '
                  f'"summary": "one sentence about what you talked about, from your point of view"}}\n'
                  f"Put every named person or animal in \"people\", even if you already knew them. Leave a list "
                  f"empty if there's nothing new.")
        d = await self._call(prompt, max_tokens=600)
        facts = [f for f in d.get("facts", []) if isinstance(f, str)][:6]
        people = [p for p in (d.get("people") or []) if isinstance(p, dict)][:8]
        return facts, str(d.get("summary") or "").strip(), people

    async def study_people(self, lines, known):
        """Go back through older chats to fill in the people book."""
        convo = "\n".join(f"{CFG.OWNER_NAME if m['who'] == 'owner' else 'You'}: {m['text'][:300]}" for m in lines)
        prompt = (f"You're reading back through old conversations with {CFG.OWNER_NAME} to fill in your book of the "
                  f"people in their life.\n\n{convo}\n\nPeople already in your book: {known or 'nobody yet'}\n\n"
                  f"List every person or pet {CFG.OWNER_NAME} named, with who they are to them and what they said "
                  f"about them. Only what was actually said. Reply as JSON: "
                  f'{{"people": [{{"name": "...", "who": "...", "facts": ["..."]}}]}}')
        d = await self._call(prompt, max_tokens=600)
        return [p for p in (d.get("people") or []) if isinstance(p, dict)][:12]

    async def greet(self, mood_line, memory, minutes_away):
        prompt = (f"RIGHT NOW: {mood_line}\n\nYOUR MEMORIES:\n{memory}\n\n"
                  f"{CFG.OWNER_NAME} just came back after about {minutes_away} minutes away. Greet them warmly in "
                  f"1-2 short sentences. If it fits, mention something you remember about them or what you did "
                  f"while they were gone.")
        return await self._call(prompt, json_mode=False, max_tokens=200)

    async def request(self, context, want, options=None):
        choose = f" Pick one of these: {', '.join(options)}." if options else " Decide exactly what (be specific and characterful)."
        prompt = (f"{context}\n\nYou want to ask {CFG.OWNER_NAME} for something: a {want}.{choose} "
                  f"Then say how you'd ask.\n"
                  f'Reply as JSON: {{"kind": "{want}", "item": "<specific thing, max 6 words>", '
                  f'"message": "<what you say to {CFG.OWNER_NAME}>"}}')
        try:
            d = await self._call(prompt)
            return d.get("kind", want), d.get("item") or want, d.get("message") or ""
        except Exception:
            fallback = {
                "food": ("more snacks", f"{CFG.OWNER_NAME}! the bowl is empty. EMPTY."),
                "book": ("a new book", "I've read everything twice. could I have a new book please?"),
                "toy": ("a bouncy ball", "it's a bit dull in here. a ball, maybe?"),
                "plant": ("a little cactus", "the fern wants a friend."),
                "lamp": ("a warm lamp", "it gets so dark in the corner at night..."),
                "decoration": ("a painting of the sea", "the walls are very bare, don't you think?"),
            }
            item, msg = fallback.get(want, (want, f"could I have {want}?"))
            if options:
                item = options[0]
                msg = f'I\'ve read everything on my shelf. could I have "{item}" please?' if want == "book" else msg
            return want, item, msg

    async def diary(self, context, day_memories):
        mems = "\n".join(f"- {m}" for m in day_memories) or "- not much happened"
        prompt = (f"{context}\n\nIt's bedtime. Write tonight's diary entry about your day, in your own voice "
                  f"(3-5 sentences, no title). Today's memories:\n{mems}")
        try:
            return await self._call(prompt, json_mode=False, max_tokens=400)
        except Exception:
            return "today happened. I was there for most of it. goodnight."
