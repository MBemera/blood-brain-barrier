"""Shared OpenRouter embedding cache (openai/text-embedding-3-small). Key read from env, never printed."""
import json, os, hashlib, sqlite3, urllib.request, time, threading

BENCH = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BENCH, "cache", "embeddings.sqlite")
MODEL = "openai/text-embedding-3-small"
_lock = threading.Lock()
STATS = {"api_calls": 0, "api_texts": 0, "cost": 0.0, "tokens": 0}

def _db():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB, timeout=60)
    c.execute("create table if not exists e(h text primary key, v text)")
    return c

def _key(t):
    return hashlib.sha256((MODEL + "\0" + t).encode()).hexdigest()

def _call(batch):
    body = json.dumps({"model": MODEL, "input": batch}).encode()
    for attempt in range(6):
        try:
            req = urllib.request.Request(OPENROUTER_URL, data=body, headers={"Authorization": "Bearer " + os.environ["DT_DEMO_OPENROUTER_KEY"], "Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read())
            STATS["api_calls"] += 1
            STATS["api_texts"] += len(batch)
            u = d.get("usage") or {}
            STATS["cost"] += float(u.get("cost") or 0)
            STATS["tokens"] += int(u.get("total_tokens") or 0)
            return [x["embedding"] for x in sorted(d["data"], key=lambda x: x["index"])]
        except Exception as e:
            time.sleep(2 * (attempt + 1))
            err = e
    raise RuntimeError("embedding failed: %r" % err)

OPENROUTER_URL = "https://openrouter.ai/api/v1/embeddings"

def embed_many(texts):
    texts = [t if t.strip() else " " for t in texts]
    with _lock:
        c = _db()
        out = {}
        missing = []
        for t in texts:
            h = _key(t)
            if h in out:
                continue
            row = c.execute("select v from e where h=?", (h,)).fetchone()
            if row:
                out[h] = json.loads(row[0])
            elif t not in missing:
                missing.append(t)
        for i in range(0, len(missing), 128):
            batch = missing[i:i+128]
            vecs = _call(batch)
            for t, v in zip(batch, vecs):
                v = [round(x, 6) for x in v]
                out[_key(t)] = v
                c.execute("insert or replace into e(h, v) values (?,?)", (_key(t), json.dumps(v)))
        c.commit(); c.close()
        return [out[_key(t)] for t in texts]
