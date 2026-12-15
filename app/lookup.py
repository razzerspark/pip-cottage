"""Looking things up online for Pip, only after the person clicks "Yes, look it up".

Sources: Wikipedia (search + page summary) and DuckDuckGo's Instant Answer API. No keys, no accounts.
Only the search words are sent.
"""
import urllib.parse

import httpx

UA = {"User-Agent": "PipCottage (https://github.com/razzerspark/pip-cottage)"}


async def search(query: str):
    findings, sources = [], []
    async with httpx.AsyncClient(timeout=15, headers=UA, follow_redirects=True) as c:
        try:
            r = await c.get("https://en.wikipedia.org/w/rest.php/v1/search/page", params={"q": query, "limit": 3})
            pages = r.json().get("pages", [])
            for p in pages[:2]:
                key = p.get("key") or p.get("title", "")
                s = (await c.get("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(key, safe=""))).json()
                if s.get("extract"):
                    findings.append(f"Wikipedia, \"{s.get('title', key)}\": {s['extract'][:900]}")
                    sources.append({"title": f"Wikipedia: {s.get('title', key)}",
                                    "url": s.get("content_urls", {}).get("desktop", {}).get("page",
                                           "https://en.wikipedia.org/wiki/" + urllib.parse.quote(key))})
        except Exception as e:
            print("wikipedia lookup failed:", repr(e))
        try:
            d = (await c.get("https://api.duckduckgo.com/", params={"q": query, "format": "json", "no_html": 1,
                                                                    "skip_disambig": 1})).json()
            text = d.get("Answer") or d.get("AbstractText")
            if text:
                findings.append(f"DuckDuckGo ({d.get('AbstractSource') or 'instant answer'}): {str(text)[:600]}")
                if d.get("AbstractURL"):
                    sources.append({"title": d.get("AbstractSource") or "DuckDuckGo", "url": d["AbstractURL"]})
        except Exception as e:
            print("duckduckgo lookup failed:", repr(e))
    return findings, sources


async def picture(query: str):
    """A freely licensed picture for a topic: only from Wikimedia Commons (never Wikipedia's own non-free images),
    with what's needed to credit it. Returns {"bytes", "credit", "url"} or None."""
    async with httpx.AsyncClient(timeout=20, headers=UA, follow_redirects=True) as c:
        try:
            r = await c.get("https://en.wikipedia.org/w/rest.php/v1/search/page", params={"q": query, "limit": 3})
            for p in r.json().get("pages", [])[:3]:
                key = p.get("key") or p.get("title", "")
                s = (await c.get("https://en.wikipedia.org/api/rest_v1/page/summary/" + urllib.parse.quote(key, safe=""))).json()
                img = (s.get("thumbnail") or {}).get("source", "")
                if "/wikipedia/commons/" not in img:     # free licences only
                    continue
                fname = urllib.parse.unquote(img.split("/")[-1])
                fname = fname.split("px-", 1)[1] if "px-" in fname else fname
                data = (await c.get(img)).content
                if len(data) > 3_000_000:
                    continue
                return {"bytes": data, "url": "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(fname),
                        "credit": f"from Wikimedia Commons ({fname}), via Wikipedia's \"{s.get('title', key)}\" page"}
        except Exception as e:
            print("picture lookup failed:", repr(e))
    return None
