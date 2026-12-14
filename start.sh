#!/bin/sh
# Pulls the latest Pip code from GitHub on every start, then runs it.
# If GitHub can't be reached, runs the last code it had (or the copy baked into the image).
REPO_URL="${REPO_URL:-https://github.com/razzerspark/pip-cottage.git}"
BRANCH="${BRANCH:-main}"
if [ -d /srv/code/.git ]; then
  git -C /srv/code fetch --depth 1 origin "$BRANCH" && git -C /srv/code reset --hard "origin/$BRANCH" \
    && echo "[pip] updated to $(git -C /srv/code log -1 --format='%h %s')" \
    || echo "[pip] update failed, running existing code"
else
  git clone --depth 1 -b "$BRANCH" "$REPO_URL" /srv/code \
    && echo "[pip] cloned $(git -C /srv/code log -1 --format='%h %s')" \
    || { echo "[pip] clone failed, using baked-in code"; cp -r /srv/baked /srv/code; }
fi
cd /srv/code
pip install -q --no-cache-dir --root-user-action=ignore -r requirements.txt || true
exec uvicorn app.main:app --host 0.0.0.0 --port 8787
