from fastapi.testclient import TestClient

from app.main import app


def test_mail_friends_saves_and_timeline():
    with TestClient(app) as c:
        assert c.get("/api/state").status_code == 200
        # write to Pip, add and remove a friend
        assert c.post("/api/mail/write", json={"body": "Hello Pip!"}).json()["ok"]
        f = c.post("/api/friends", json={"name": "Sam", "who": "a friend"}).json()
        assert any(x["name"] == "Sam" for x in c.get("/api/mail").json()["cast"])
        assert c.delete(f"/api/friends/{f['id']}").json()["ok"]
        assert c.delete("/api/friends/grandma").status_code == 404     # the built-in cast can't be removed
        # the postman, and a post on the timeline
        assert c.post("/api/mail/deliver_now").json()["ok"]
        assert c.post("/api/timeline/post_now").json()["posts"] >= 1
        assert "article" in c.get("/timeline").text
        # a new game keeps the old Pip, and loading him brings everything back
        first = c.get("/api/saves").json()["current"]["id"]
        c.post("/api/chat", json={"text": "remember the blue kite"})
        assert c.post("/api/saves/new", json={}).json()["ok"]
        s = c.get("/api/saves").json()
        assert s["current"]["id"] != first and any(x["id"] == first for x in s["saves"])
        assert c.get("/api/mail").json()["letters"] == []
        assert c.post(f"/api/saves/load/{first}", json={}).json()["ok"]
        state = c.get("/api/state").json()
        assert any("blue kite" in m["text"] for m in state["chat"])
        assert len(c.get("/api/mail").json()["letters"]) >= 2
        assert c.get("/api/saves").json()["current"]["id"] == first


def test_each_pip_keeps_his_own_personality():
    with TestClient(app) as c:
        first = c.get("/api/saves").json()["current"]["id"]
        assert c.post("/api/personality", json={"preset": "dreamy"}).json()["ok"]
        assert "dreamy" in c.get("/api/settings").json()["soul"]
        assert c.post("/api/saves/new", json={"personality": "grumpy", "name": "Grumble"}).json()["ok"]
        assert "grumpy" in c.get("/api/settings").json()["soul"]
        assert c.post(f"/api/saves/load/{first}", json={}).json()["ok"]
        assert "dreamy" in c.get("/api/settings").json()["soul"]
        assert c.get("/api/personalities").json()["prompt"].startswith("I'm setting up Pip's Cottage")


def test_pip_knows_who_his_friends_are():
    """The friends list is in Pip's head, so he doesn't invent who Mr Bramble is."""
    from app import main
    block = main.brain.people_block() if main.brain else None
    if block is None:
        from app.brain import Brain
        b = Brain(); b.people = main.mailbox.people; block = b.people_block()
    assert "Mr Bramble" in block and "hedgehog" in block
    assert "Grandma Owl" in block and "Never invent" in block


def test_brain_chooser_can_be_backed_out_of(tmp_path, monkeypatch):
    """Opening 'Choose a different brain' must not stop his brain, and Back must leave it as it was."""
    import app.main as m
    class FakeEngine:
        status = "ready"; choosing = False; stopped = 0
        def stop(self): self.stopped += 1
    fe = FakeEngine()
    monkeypatch.setattr(m, "engine", fe)
    from fastapi.testclient import TestClient
    with TestClient(m.app) as c:
        monkeypatch.setattr(m, "engine", fe)
        assert c.post("/api/brain/change").json()["ok"]
        assert fe.choosing and fe.status == "ready" and fe.stopped == 0
        assert c.post("/api/brain/keep").json()["ok"]
        assert not fe.choosing and fe.status == "ready" and fe.stopped == 0


def test_closed_ollama_does_not_block_the_game(tmp_path, monkeypatch):
    """If he uses Ollama and it isn't open, he lives on instincts instead of trapping you in the brain chooser."""
    import asyncio
    from app import engine as E, ollama_help
    eng = E.Engine.__new__(E.Engine)
    eng.prefs = {"brain": "ollama"}; eng.prefs_path = tmp_path / "brain.json"
    eng.status = "idle"; eng.error = ""; eng.choosing = False; eng.proc = None
    monkeypatch.setattr(E, "detect_hardware", lambda: {"gpus": [], "ram_gb": 8, "recommended": "small"})
    monkeypatch.setattr(ollama_help, "start_app", lambda: False)
    async def none(self): return []
    monkeypatch.setattr(E.Engine, "_ollama_models", none)
    async def run():
        await eng.boot(object())
        assert eng.status == "instincts" and "Ollama" in eng.error
        eng.prefs["brain"] = "builtin"   # stop the background watcher
    asyncio.run(run())
