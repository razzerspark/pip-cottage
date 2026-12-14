# Privacy: what Pip's cottage does with your computer

Plain English, no small print. If anything here is ever wrong, that's a bug: please open an issue.

## What it connects to

| When | Where | Why |
|---|---|---|
| Only if you choose a brain on the welcome screen (once) | `github.com/ggml-org/llama.cpp` (official releases) | Download the llama.cpp engine that runs the brain |
| Only if you choose a brain (once) | `huggingface.co/unsloth/...` | Download the brain model you picked |
| Only if you tick "show the real weather" | `get.geojs.io` | Work out a rough location (about 10 km) from your internet connection |
| Only if you tick "show the real weather", every 15 minutes | `api.open-meteo.com` | Get the weather for that rough location |

That's the complete list. There are **no accounts, no analytics, no tracking and no "phone home"**.
The desktop app never updates itself; you download new versions yourself.

## Your conversations
Pip's brain runs **on your own computer** (or on your own Ollama). What you say to Pip is never
sent to Anthropic, the developer, or anyone else.

## What it stores, and where
- `%APPDATA%\PipCottage`: Pip's life (`world.json`: memories, diary, chats), personality
  (`soul.md`), and your choices (`brain.json`, `settings.json`).
- `%LOCALAPPDATA%\PipCottage`: the downloaded engine and brain model.
- Your rough location is **never stored**; it's kept in memory while the app runs.

To remove everything, delete those two folders. The About tab also has a button that deletes the
downloaded brain.

## About the AI
Pip is an AI character. It stays in character, but if you sincerely ask whether you're talking to
an AI, it will tell you the truth. The app itself was built with Claude, Anthropic's AI.
