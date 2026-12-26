"""LLM provider abstraction: none, local Ollama, or any OpenAI-compatible hosted API (all via env vars)."""
import json, os, urllib.request


def _post(url, body, headers=None):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=90) as res:
        return json.load(res)


def get_llm():
    """Return a callable(system, user) -> text, or None for deterministic mode."""
    kind = os.getenv("LLM_PROVIDER", "none").lower()
    msgs = lambda s, u: [{"role": "system", "content": s}, {"role": "user", "content": u}]
    if kind == "ollama":
        url, model = os.getenv("OLLAMA_URL", "http://localhost:11434"), os.getenv("OLLAMA_MODEL", "llama3.1")
        return lambda s, u: _post(f"{url}/api/chat", {"model": model, "messages": msgs(s, u), "stream": False,
                                                      "options": {"temperature": 0}})["message"]["content"]
    if kind == "hosted":
        url, key, model = (os.getenv(k) for k in ("LLM_API_URL", "LLM_API_KEY", "LLM_MODEL"))
        if not (url and key and model):
            raise RuntimeError("Set LLM_API_URL, LLM_API_KEY and LLM_MODEL for the hosted provider.")
        return lambda s, u: _post(url, {"model": model, "messages": msgs(s, u), "temperature": 0},
                                  {"Authorization": f"Bearer {key}"})["choices"][0]["message"]["content"]
    return None
