"""Pip's library: the books, songs and TV shows it can enjoy (lists in app/data, one title per line)."""
import random
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data"


@lru_cache(maxsize=None)
def titles(kind):
    """kind: books | songs | tv"""
    try:
        return tuple(t.strip() for t in (DATA / f"{kind}.txt").read_text(encoding="utf-8").splitlines() if t.strip())
    except FileNotFoundError:
        return ()


def pick(kind, avoid=(), n=1):
    pool = titles(kind)
    if not pool:
        return [] if n > 1 else None
    avoid = set(avoid)
    out = []
    for _ in range(n * 20):
        t = random.choice(pool)
        if t not in avoid and t not in out:
            out.append(t)
            if len(out) == n:
                break
    return out if n > 1 else (out[0] if out else random.choice(pool))


@lru_cache(maxsize=None)
def _all_lower():
    return frozenset(t.lower() for k in ("books", "songs", "tv") for t in titles(k))


def is_title(text):
    return text.strip().strip('"').lower() in _all_lower()
