"""OpenRouter chat helper with cost accounting. Key from env, never printed."""
import json, os, time, urllib.request

URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "google/gemini-3.5-flash-lite"
STATS = {"calls": 0, "cost": 0.0, "prompt_tokens": 0, "completion_tokens": 0, "errors": 0}

def chat(messages, max_tokens=200, temperature=0.0):
    body = json.dumps({"model": MODEL, "messages": messages, "max_tokens": max_tokens, "temperature": temperature, "usage": {"include": True}}).encode()
    err = None
    for attempt in range(6):
        try:
            req = urllib.request.Request(URL, data=body, headers={"Authorization": "Bearer " + os.environ["DT_DEMO_OPENROUTER_KEY"], "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read())
            if "choices" not in d:
                raise RuntimeError(str(d)[:300])
            u = d.get("usage") or {}
            STATS["calls"] += 1
            STATS["cost"] += float(u.get("cost") or 0)
            STATS["prompt_tokens"] += int(u.get("prompt_tokens") or 0)
            STATS["completion_tokens"] += int(u.get("completion_tokens") or 0)
            return d["choices"][0]["message"]["content"] or ""
        except Exception as e:
            err = e; STATS["errors"] += 1
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("chat failed: %r" % err)

def key_usage():
    req = urllib.request.Request("https://openrouter.ai/api/v1/key", headers={"Authorization": "Bearer " + os.environ["DT_DEMO_OPENROUTER_KEY"]})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read())["data"]
    return {"usage": d.get("usage"), "limit": d.get("limit"), "limit_remaining": d.get("limit_remaining")}
