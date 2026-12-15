"""A1 honesty fixes: Pip never says he's doing something the world didn't actually start,
and the chat prompt only says "never refuse" when 'a mind of his own' is off."""
import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from app.memory import Store
from app.world import World


def fresh(tmp_path):
    w = World(Path(tmp_path) / "world.json", Store(Path(tmp_path)))
    w.load()
    return w


# ---------- the chat prompt follows "a mind of his own" ----------

def _prompt_for(monkeypatch, own_mind):
    from app import brain as brain_mod
    monkeypatch.setattr(brain_mod.CFG, "LLM_ENABLED", True)
    b = brain_mod.Brain()
    b.connected, b.model_name = True, "test-model"
    seen = {}

    async def fake_post(base, payload, json_mode, chat=False):
        seen["system"] = payload["messages"][0]["content"]
        return "sure!\nDO: read"

    b._post = fake_post
    reply, _ = asyncio.run(b.chat("content", "", [], "read a book?", False, own_mind=own_mind))
    assert reply == "sure!" and b.last_do == "read"
    return seen["system"]


def test_never_refuse_only_without_a_mind_of_his_own(monkeypatch):
    assert "never refuse" in _prompt_for(monkeypatch, own_mind=False)
    with_mind = _prompt_for(monkeypatch, own_mind=True)
    assert "never refuse" not in with_mind and "mind of your own" in with_mind


# ---------- the world checks first, then his words match ----------

def test_a_brain_choice_that_cannot_happen_is_not_announced(tmp_path):
    w = fresh(tmp_path)
    w.start("read:no-such-shelf", "time to read my new book!")
    assert w.c["action"]["type"] == "wander"
    assert w.c["thought"] != "time to read my new book!"


def test_a_real_choice_is_still_announced(tmp_path):
    w = fresh(tmp_path)
    opt = next(o["id"] for o in w.options() if o["id"].startswith("read:"))
    w.start(opt, "time to read!")
    assert w.c["action"]["type"] == "read" and w.c["thought"] == "time to read!"


def test_a_stale_brain_plan_is_dropped_if_no_longer_possible(tmp_path):
    w = fresh(tmp_path)
    w.c["action"] = None
    w.s["meta"]["brain_next"] = {"act": "read:no-such-shelf", "thought": "reading time!", "idea": None,
                                 "t": __import__("time").time()}
    w._choose(allow_llm=False)
    assert w.c["thought"] != "reading time!"
    assert "brain_next" not in w.s["meta"]


def test_chat_reply_matches_what_the_world_did():
    from app import main
    with TestClient(main.app):
        w = main.world
        # something he can't do at all: he says so instead of "on my way!"
        assert main.do_brain_action("juggle", "on my way to juggle!") in main.CANT_NOW
        # something he can do: the reply stands, and he's really doing it
        assert main.do_brain_action("read", "ooh yes, reading!") == "ooh yes, reading!"
        assert w.c["action"]["type"] == "read"
        # a mind of his own puts it off: he says that (and it's on his later list), not "okay!"
        old = w.consent
        w.consent = lambda a, act: "can I finish my book first? I'll do it right after!"
        try:
            said = main.do_brain_action("go_garden", "okay, off to the garden!")
        finally:
            w.consent = old
        assert said == "can I finish my book first? I'll do it right after!"
        assert any(x["what"] == "visit:garden" for x in w.s["meta"]["later"])
        assert w.c["action"]["type"] == "read"
        # leave the shared app world as we found it for the other tests
        w.s["meta"]["later"] = [x for x in w.s["meta"]["later"] if x["what"] != "visit:garden"]
        w.c["action"] = None
