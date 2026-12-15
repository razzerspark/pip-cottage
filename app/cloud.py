"""Free online brains: AI services with a free tier that Pip can think with, using the person's own key.

Nothing here is used unless the person picks it. When it is, Pip's conversations and thoughts are sent to that
company, so the app says so plainly before anything is switched on.

Free tiers have small daily limits, so Pip runs on a budget: his own idle decisions mostly use instinct, and the
brain is kept for talking with you, letters, his diary and his hobbies. If a service says "slow down", he rests.
"""
import httpx

# models that can't hold a conversation (speech, pictures, search indexes, safety filters)
NOT_CHAT = ["whisper", "tts", "embed", "rerank", "guard", "moderation", "transcribe", "dall-e", "imagen", "image-",
            "audio", "speech", "playai", "clip"]

PROVIDERS = {
    "groq": {"name": "Groq", "base": "https://api.groq.com/openai/v1", "key_url": "https://console.groq.com/keys",
             "budget": 600, "prefer": ["llama-3.3-70b", "llama-4", "qwen", "gpt-oss", "llama"],
             "note": "Very fast. Free tier with daily limits per model."},
    "gemini": {"name": "Google Gemini", "base": "https://generativelanguage.googleapis.com/v1beta/openai",
               "key_url": "https://aistudio.google.com/apikey", "budget": 200,
               "prefer": ["flash-lite", "flash"], "avoid": ["pro", "image", "tts", "embedding", "live", "audio"],
               "note": "Free tier with daily limits. Google may use free-tier conversations to improve its products."},
    "nvidia": {"name": "NVIDIA NIM", "base": "https://integrate.api.nvidia.com/v1", "key_url": "https://build.nvidia.com",
               "budget": 600, "prefer": ["llama-3.3-70b", "llama-3.1-70b", "qwen", "mistral", "llama"],
               "avoid": ["embed", "rerank", "guard", "vision", "vl", "parse", "reward", "coder"],
               "note": "Free developer access with a per-minute limit."},
    "openrouter": {"name": "OpenRouter (free models)", "base": "https://openrouter.ai/api/v1",
                   "key_url": "https://openrouter.ai/keys", "budget": 45, "free_only": True,
                   "prefer": ["llama-3.3-70b", "qwen", "gemma", "mistral", "llama", "deepseek"],
                   "note": "Only 50 free requests a day (more if you ever buy credits), so Pip thinks sparingly."},
    "other": {"name": "Another service (OpenAI-style)", "base": "", "key_url": "", "budget": 300, "prefer": [],
              "note": "Any service with an OpenAI-style chat API, including ones you run yourself."},
}


def public():
    return {k: {kk: v[kk] for kk in ("name", "base", "key_url", "note", "budget")} for k, v in PROVIDERS.items()}


async def list_models(provider, key, base=None):
    """The chat models this key can use, best first for Pip."""
    p = PROVIDERS[provider]
    base = (base or p["base"]).rstrip("/")
    async with httpx.AsyncClient(timeout=20) as c:
        r = await c.get(base + "/models", headers={"Authorization": f"Bearer {key}"})
        r.raise_for_status()
        data = r.json().get("data", r.json().get("models", []))
    ids = []
    for m in data:
        mid = (m.get("id") or m.get("name") or "").removeprefix("models/")
        if not mid:
            continue
        if p.get("free_only"):
            pr = m.get("pricing") or {}
            if not (mid.endswith(":free") or (str(pr.get("prompt", "1")) in ("0", "0.0") and str(pr.get("completion", "1")) in ("0", "0.0"))):
                continue
        if any(a in mid.lower() for a in p.get("avoid", []) + NOT_CHAT):
            continue
        ids.append(mid)

    def rank(mid):
        low = mid.lower()
        for i, want in enumerate(p["prefer"]):
            if want in low:
                return (i, len(mid))
        return (len(p["prefer"]), len(mid))
    return sorted(set(ids), key=rank)


async def test(base, key, model):
    """One tiny request, so problems show up now rather than when Pip tries to talk."""
    async with httpx.AsyncClient(timeout=40) as c:
        r = await c.post(base.rstrip("/") + "/chat/completions", headers={"Authorization": f"Bearer {key}"},
                         json={"model": model, "max_tokens": 20,
                               "messages": [{"role": "user", "content": "Say hello in three words."}]})
        if r.status_code >= 400:
            raise RuntimeError(f"{r.status_code}: {r.text[:200]}")
        return r.json()["choices"][0]["message"].get("content") or "ok"
