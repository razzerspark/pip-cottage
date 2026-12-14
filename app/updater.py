"""In-app updates for the desktop .exe: check GitHub for a newer release, and install it only
when the person clicks Update. Pip's life (memories, diary, soul) is never touched.

The new .exe must match BOTH the .sha256 file published with the release and the SHA256
digest GitHub records for the upload, or it is thrown away.
"""
import hashlib
import os
import re
import sys
from pathlib import Path

import httpx

REPO = "razzerspark/pip-cottage"
API = f"https://api.github.com/repos/{REPO}/releases/latest"


def current_version(version_string: str):
    m = re.search(r"v(\d+)\.(\d+)\.(\d+)", version_string or "")
    return tuple(int(x) for x in m.groups()) if m else None  # None = test build or running from source


def exe_path():
    return Path(sys.executable) if getattr(sys, "frozen", False) else None


def cleanup_old():
    """After a successful update the previous .exe is left as PipCottage.exe.old; remove it."""
    exe = exe_path()
    if exe:
        old = exe.with_name(exe.name + ".old")
        try:
            old.unlink(missing_ok=True)
        except OSError:
            pass


async def check(version_string):
    async with httpx.AsyncClient(timeout=20, headers={"Accept": "application/vnd.github+json"}) as c:
        rel = (await c.get(API)).json()
    tag = rel.get("tag_name", "")
    latest = current_version(tag)
    mine = current_version(version_string)
    assets = {a["name"]: a for a in rel.get("assets", [])}
    return {
        "current": version_string, "latest": tag, "notes": (rel.get("body") or "")[:3000],
        "page": rel.get("html_url"),
        "available": bool(latest and mine and "PipCottage.exe" in assets and latest > mine),
        "test_build": mine is None,
        "can_install": exe_path() is not None,
    }


async def install(progress):
    """Download, double-check, and swap in the new .exe. Returns the path to launch."""
    exe = exe_path()
    if not exe:
        raise RuntimeError("Updating only works in the .exe. Running from source? Use git pull instead.")
    async with httpx.AsyncClient(timeout=httpx.Timeout(30, read=120), follow_redirects=True,
                                 headers={"Accept": "application/vnd.github+json"}) as c:
        rel = (await c.get(API)).json()
        assets = {a["name"]: a for a in rel.get("assets", [])}
        if "PipCottage.exe" not in assets or "PipCottage.exe.sha256" not in assets:
            raise RuntimeError("This release is missing its .exe or fingerprint file, so Pip won't install it.")
        published = (await c.get(assets["PipCottage.exe.sha256"]["browser_download_url"])).text.split()[0].lower()
        recorded = str(assets["PipCottage.exe"].get("digest", "")).removeprefix("sha256:").lower()
        if len(published) != 64 or (recorded and recorded != published):
            raise RuntimeError("The release's fingerprints don't agree with each other, so Pip won't install it.")
        new = exe.with_name(exe.name + ".new")
        h = hashlib.sha256()
        async with c.stream("GET", assets["PipCottage.exe"]["browser_download_url"]) as r:
            r.raise_for_status()
            total, done = int(r.headers.get("content-length", 0)), 0
            with open(new, "wb") as f:
                async for chunk in r.aiter_bytes(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
                    done += len(chunk)
                    progress(done, total)
    if h.hexdigest() != published:
        new.unlink(missing_ok=True)
        raise RuntimeError("The download didn't match its fingerprint, so it was deleted. Nothing was changed.")
    old = exe.with_name(exe.name + ".old")
    try:
        old.unlink(missing_ok=True)
        os.replace(exe, old)   # Windows lets a running .exe be renamed, just not overwritten
        os.replace(new, exe)
    except PermissionError:
        new.unlink(missing_ok=True)
        if old.exists() and not exe.exists():
            os.replace(old, exe)
        raise RuntimeError(f"Windows won't let Pip change files in {exe.parent}. "
                           "Move PipCottage.exe to a folder you own (like Documents) and try again.")
    return str(exe)
