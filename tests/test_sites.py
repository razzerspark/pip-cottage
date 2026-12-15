import asyncio
from pathlib import Path

from app.memory import Store


def test_websites_get_made_without_a_brain_and_listed_on_his_web(tmp_path, monkeypatch):
    import app.main as m
    from app.hobbies import Hobbies, render_home
    from fastapi.testclient import TestClient
    h = Hobbies(Path(tmp_path) / "hobbies.json", Store(Path(tmp_path)), Path(tmp_path) / "sites")
    i = h.adopt("lighthouses", "saw one in a book", "pip")
    h.learned(i, ["The tallest is in Japan", "Lenses are called Fresnel lenses"], [], "memory")
    h.learned(i, ["Keepers lived in them", "Some flash in patterns"], [], "memory")
    i["keen"] = 55
    monkeypatch.setattr(m, "hobbies", h)
    assert m.site_topic().lower() == "lighthouses"
    with TestClient(m.app) as c:
        m.brain.connected = False
        asyncio.run(m.do_website())                   # no brain connected: a simple page from his notes
        site = h.d["sites"][0]
        page = (Path(tmp_path) / "sites" / site["slug"] / "index.html").read_text(encoding="utf-8")
        assert "Fresnel" in page and "all my websites" in page
        assert m.site_topic() is None                 # nothing new to add yet
        home = c.get("/sites/")
        assert home.status_code == 200 and "Lighthouses page" in home.text and "sandbox" in home.headers["content-security-policy"]
        assert c.get(f"/sites/{site['slug']}/").status_code == 200
        assert c.get("/api/state").json()["sites"]["n"] == 1
    assert "Nothing here yet" in render_home([])
