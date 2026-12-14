# Privacy: what Pip's cottage does with your computer

Plain English, no small print. If anything here is ever wrong, that's a bug: please open an issue.

## What it connects to

| When | Where | Why |
|---|---|---|
| Only if you choose a brain on the welcome screen (once) | `github.com/ggml-org/llama.cpp` (official releases) | Download the llama.cpp engine that runs the brain |
| Only if you choose a brain (once) | `huggingface.co/unsloth/...` | Download the brain model you picked |
| Only if you tick "show the real weather" | `get.geojs.io` | Work out a rough location (about 10 km) from your internet connection |
| Only if you tick "show the real weather", every 15 minutes | `api.open-meteo.com` | Get the weather for that rough location |
| When the app starts, if "check for updates" is on (it is by default; switch it off in Menu → Updates) | `api.github.com/repos/razzerspark/pip-cottage` | See whether there's a newer version |
| Only if "Let Pip look things up online" is on **and** you click **Yes, look it up** for that search | `en.wikipedia.org`, `api.duckduckgo.com` | Search for the exact words shown to you, so Pip can answer your question |
| Only when you click **Update** | `github.com/razzerspark/pip-cottage/releases` | Download the new version |

That's the complete list. There are **no accounts, no analytics, no tracking and no "phone home"**.
Updates are never installed without your click, and the new .exe must match two published
SHA256 fingerprints (the release's `.sha256` file and GitHub's own record) or it's thrown away.

## Your conversations
Pip's brain runs **on your own computer** (or on your own Ollama). What you say to Pip is never
sent to Anthropic, the developer, or anyone else.

## What it stores, and where
- `%APPDATA%\PipCottage`: Pip's life (`world.json`), personality (`soul.md`), your choices
  (`prefs.json`, `brain.json`, `settings.json`), and Pip's memory of you:
  - `chats\`: every message you and Pip have exchanged, one file per month, so Pip can remember
    past conversations;
  - `notes.json`: short notes Pip writes after you chat (facts you've told it, what you talked
    about). You can read every note in the **memories** tab and delete any of them;
  - `backups\`: a copy after each memory write (the last 20 of each file plus one per day for 30
    days), so a damaged file can be restored automatically. Damaged files are kept as
    `*.damaged-*.json`, never silently thrown away.
- `things\`: the pictures of things Pip has made, and `saves\`: every saved Pip from **New game**.
- `%LOCALAPPDATA%\PipCottage`: the downloaded engine and brain model.
- Your rough location is **never stored**; it's kept in memory while the app runs.
- If you turn on **Start with Windows**, one entry named `PipCottage` is added to your user's
  startup list (`HKCU\...\CurrentVersion\Run`). Turning the setting off removes it; you can also
  see it in Task Manager → Startup apps.

These folders are separate from the app itself, so updating, moving or replacing the `.exe` (or its
whole folder) never touches Pip. The only things next to the `.exe` are a copy of his timeline page
and its pictures, which are rebuilt from his data whenever the app starts. **Settings → System** shows
where his folder is and has an **Open this folder** button.

To remove everything, use **Settings → System → Delete Pip completely** (type his name to confirm).
The app closes and removes his folder, the timeline copy, and, if you tick the box, the downloaded
brain. You can also just delete the two folders yourself.

## About the AI
Pip is an AI character. It stays in character, but if you sincerely ask whether you're talking to
an AI, it will tell you the truth. The app itself was built with Claude, Anthropic's AI.


## Pip's mail, friends and timeline

- **Letters** (`mail.json` in Pip's data folder) are written on your PC by Pip's brain, or picked from ready-written ones when there's no brain. They're fiction: nobody real sends or receives them, and nothing is posted anywhere.
- **Friends you add** to Pip's world are saved in the same file, built only from what you type in the Add a friend form. Pip never turns people from your chats into characters by himself. Remove a friend and their letters go too.
- **Pip's timeline** (`timeline.json`, photos in `timeline_photos`) stays on your PC. The desktop app also writes `Pips Timeline.html` and a `Pips Timeline files` folder next to the app so you can open the page in your browser. It isn't uploaded or shared anywhere.
