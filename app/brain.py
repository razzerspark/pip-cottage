"""The mind: turns world context into decisions, chat, requests and diary entries via an LLM.

Every method has a non-LLM fallback so the creature keeps living if the model is offline.
"""
import json
import random
import re

import httpx

from .config import CFG, load_soul

KINDS = "food, book, toy, plant, lamp, decoration"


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


class Brain:
    def __init__(self):
        self.client = httpx.AsyncClient(timeout=CFG.LLM_TIMEOUT)
        self.soul = load_soul()
        self.status = "unknown"
        self.last_error = ""
        self.model_name = CFG.LLM_MODEL
        self.base_url = CFG.LLM_BASE_URL
        self.source = CFG.LLM_BASE_URL
        self.connected = CFG.LLM_ENABLED  # desktop app: False until the person sets a brain up

    def use(self, base_url, model, source):
        """Point the brain at a server (built-in engine or Ollama)."""
        self.base_url, self.model_name, self.source, self.connected = base_url, model, source, True
        self.status, self.last_error = "ok", ""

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
                f"{CFG.OWNER_NAME} is the person who looks after your cottage and talks to you sometimes. "
                f"You can ask {CFG.OWNER_NAME} for things, but they may say no. "
                f"Stay in character and keep everything short (1-3 sentences). Don't bring up being an AI yourself, "
                f"but if {CFG.OWNER_NAME} sincerely asks whether they are talking to an AI, be honest: you are an "
                f"AI character, then carry on being yourself. /no_think")

    async def _call(self, user, json_mode=True, max_tokens=300, history=None):
        if not CFG.LLM_ENABLED or not self.connected:
            raise RuntimeError("no brain connected")
        try:
            model = await self._model()
        except Exception as e:
            self.status, self.last_error = "error", f"{type(e).__name__}: {e}"[:300]
            raise
        # Qwen3-style models think out loud unless told not to; ask in the user turn too, where they listen best.
        msgs = [{"role": "system", "content": self.system()}] + (history or []) + \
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

    async def _post(self, base, payload, json_mode):
        async def once(p):
            r = await self.client.post(base.rstrip("/") + "/chat/completions", json=p,
                                       headers={"Authorization": f"Bearer {CFG.LLM_API_KEY}"})
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
            return msg.get("content") or "", msg.get("reasoning_content") or msg.get("reasoning") or ""
        if not json_mode:
            text, _ = await once(payload)
            return re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        text, thoughts = await once({**payload, "response_format": {"type": "json_object"}})
        for candidate in (text, thoughts):  # some servers put the answer in a separate reasoning field
            try:
                return _parse_json(candidate)
            except ValueError:
                pass
        # Empty or non-JSON answer (often the model "thought" until it ran out of room): ask once more, plainly.
        text, thoughts = await once(payload)
        for candidate in (text, thoughts):
            try:
                return _parse_json(candidate)
            except ValueError:
                pass
        raise ValueError(f"no JSON in reply: {(text or thoughts)[:120]!r}")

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

    async def chat(self, context, history, text, asleep):
        hist = []
        for m in history[-12:]:
            hist.append({"role": "user" if m["who"] == "owner" else "assistant", "content": m["text"]})
        prompt = (f"[Situation]\n{context}\n\n"
                  + ("[You were fast asleep and this just woke you.]\n" if asleep else "")
                  + f"[{CFG.OWNER_NAME} says]: {text}\n\n"
                  'Reply as JSON: {"reply": "<what you say back>", '
                  f'"request": null or {{"kind": "<one of: {KINDS}>", "item": "<specific thing>"}}}}\n'
                  f"Only include a request if you genuinely want something from {CFG.OWNER_NAME} right now.")
        try:
            d = await self._call(prompt, history=hist)
            req = d.get("request")
            return str(d.get("reply") or "...").strip(), req if isinstance(req, dict) and req.get("item") else None
        except Exception:
            if not self.connected:  # no brain set up: Pip can't talk, so it answers in noises, honestly
                return random.choice(["*happy little chirp*", "*tilts head and blinks at you*", "*hoot?*",
                                      "*fluffs up its feathers*"]), None
            return random.choice(["*blinks at you* ...my head feels foggy right now.",
                                  "mm? sorry, I can't think straight at the moment.",
                                  "*hums* words are hard today."]), None

    async def request(self, context, want):
        prompt = (f"{context}\n\nYou want to ask {CFG.OWNER_NAME} for something: a {want}. "
                  f"Decide exactly what (be specific and characterful) and how you'd ask.\n"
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
            return want, item, msg

    async def diary(self, context, day_memories):
        mems = "\n".join(f"- {m}" for m in day_memories) or "- not much happened"
        prompt = (f"{context}\n\nIt's bedtime. Write tonight's diary entry about your day, in your own voice "
                  f"(3-5 sentences, no title). Today's memories:\n{mems}")
        try:
            return await self._call(prompt, json_mode=False, max_tokens=400)
        except Exception:
            return "today happened. I was there for most of it. goodnight."
