from fastapi.testclient import TestClient

from app.main import app
from app.memory import Store


def test_delete_everything_needs_his_name_then_starts_fresh():
    from app import main
    with TestClient(app) as c:
        c.post("/api/chat", json={"text": "remember the red umbrella"})
        c.post("/api/mail/write", json={"body": "hi"})
        before = main.pip_id()
        assert c.post("/api/wipe", json={"confirm": "nope"}).status_code == 400
        assert any("red umbrella" in m["text"] for m in c.get("/api/state").json()["chat"])   # nothing gone yet
        r = c.post("/api/wipe", json={"confirm": main.CFG.CREATURE_NAME.upper()}).json()
        assert r["ok"] and not r["quit"]
        s = c.get("/api/state").json()
        assert not s["chat"] and main.pip_id() != before
        assert c.get("/api/saves").json()["saves"] == [] or all(x["id"] != before for x in c.get("/api/saves").json()["saves"])
        assert not Store.frozen
        c.post("/api/chat", json={"text": "hello again"})          # the new Pip saves normally
        assert any("hello again" in m["text"] for m in c.get("/api/state").json()["chat"])
