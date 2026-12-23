"""Adapters giving every memory system the same interface for the BBB benchmark.

Common interface:
  start()                  launch / open (cold start measured around this + first ping)
  ping()                   trivial round trip
  add(scope, items)        items: list of dict(id, text, ts_ms, session, vector|None)
  search(scope, query, k, qvec|None) -> list of dict(id, text)   ranked
  close()
  kill()                   SIGKILL the server process (in-process systems: close without flush hooks)
  disk_bytes()
  footprint_bytes()
"""
import json, os, sys, time, subprocess, shutil, sqlite3, math, re, threading, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH = os.path.join(ROOT, "bench")

def dir_size(p):
    if os.path.isfile(p):
        return os.path.getsize(p)
    tot = 0
    for d, _, fs in os.walk(p):
        for f in fs:
            try:
                tot += os.path.getsize(os.path.join(d, f))
            except OSError:
                pass
    return tot

class StdioJsonRpc:
    def __init__(self, cmd, env=None):
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1, env=env)
        self.n = 0
    def call(self, method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            self.n += 1
            msg["id"] = self.n
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        if notify:
            return None
        while True:
            line = self.p.stdout.readline()
            if line == "":
                raise RuntimeError("server closed stdout")
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if r.get("id") == self.n:
                return r
    def init(self):
        self.call("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "bbb-bench", "version": "1"}})
        self.call("notifications/initialized", notify=True)
    def tool(self, name, args):
        r = self.call("tools/call", {"name": name, "arguments": args})
        if "error" in r:
            raise RuntimeError(str(r["error"]))
        res = r["result"]
        txt = "".join(c.get("text", "") for c in res.get("content", []))
        return txt, res
    def alive(self):
        return self.p.poll() is None
    def close(self):
        try:
            self.p.stdin.close()
        except Exception:
            pass
        try:
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()
    def kill(self):
        self.p.kill()
        self.p.wait()
    def rss_kb(self):
        try:
            with open(f"/proc/{self.p.pid}/status") as f:
                for l in f:
                    if l.startswith("VmHWM:"):
                        return int(l.split()[1])
        except OSError:
            pass
        return None

class BBB:
    name = "blood-brain-barrier"
    in_process = False
    def __init__(self, workdir, use_vectors=False):
        self.dir = os.path.join(workdir, "bbb-data")
        self.use_vectors = use_vectors
    def start(self):
        self.rpc = StdioJsonRpc([os.path.join(ROOT, "bin/bbb"), "--data", self.dir, "mcp"])
        self.rpc.init()
    def ping(self):
        self.rpc.call("ping", {})
    def add(self, scope, items):
        for it in items:
            args = {"content": it["text"], "scope": {"session": scope}, "tags": [it["id"]],
                    "source": it.get("session", ""), "valid_from": it.get("ts_ms")}
            if it.get("vector") is not None:
                args["embedding"] = it["vector"]
            if it.get("subject"):
                args.update({"subject": it["subject"], "predicate": it.get("predicate", ""), "object": it.get("object", ""), "tier": "semantic"})
                self.rpc.tool("bbb_remember", args)
            else:
                self.rpc.tool("bbb_observe", args)
    def search(self, scope, query, k, qvec=None):
        args = {"query": query, "scope": {"session": scope}, "limit": k}
        if qvec is not None:
            args["query_vector"] = qvec
        txt, res = self.rpc.tool("bbb_recall", args)
        data = json.loads(txt)
        out = []
        for h in data.get("hits", []):
            rec = h["record"]
            rid = rec["tags"][0] if rec.get("tags") else rec["id"]
            out.append({"id": rid, "text": rec["content"]})
        return out
    def close(self):
        self.rpc.close()
    def kill(self):
        self.rpc.kill()
    def rss_kb(self):
        return self.rpc.rss_kb()
    def disk_bytes(self):
        return dir_size(self.dir)
    def footprint_bytes(self):
        return os.path.getsize(os.path.join(ROOT, "bin/blood-brain-barrier"))

class OfficialMemory:
    """@modelcontextprotocol/server-memory: one entity per scope; each item is one observation."""
    name = "mcp-server-memory"
    in_process = False
    def __init__(self, workdir, use_vectors=False):
        self.dir = workdir
        self.file = os.path.join(workdir, "official-memory.jsonl")
        self.scopes = set()
    def start(self):
        env = dict(os.environ, MEMORY_FILE_PATH=self.file)
        self.rpc = StdioJsonRpc(["node", os.path.join(BENCH, "npm-comp/node_modules/@modelcontextprotocol/server-memory/dist/index.js")], env=env)
        self.rpc.init()
    def ping(self):
        self.rpc.call("ping", {})
    def add(self, scope, items):
        if scope not in self.scopes:
            self.rpc.tool("create_entities", {"entities": [{"name": scope, "entityType": "scope", "observations": []}]})
            self.scopes.add(scope)
        obs = [f"[{it['id']}] {it['text']}" for it in items]
        for i in range(0, len(obs), 200):
            self.rpc.tool("add_observations", {"observations": [{"entityName": scope, "contents": obs[i:i+200]}]})
    def _parse(self, txt, scope):
        try:
            data = json.loads(txt)
        except json.JSONDecodeError:
            return []
        out = []
        for e in data.get("entities", []):
            if e.get("name") != scope:
                continue
            for o in e.get("observations", []):
                m = re.match(r"\[(.*?)\] (.*)", o, re.S)
                if m:
                    out.append({"id": m.group(1), "text": m.group(2)})
        return out
    def search(self, scope, query, k, qvec=None):
        # Native behaviour: substring match of the whole query -> usually empty for natural questions.
        txt, _ = self.rpc.tool("search_nodes", {"query": query})
        res = self._parse(txt, scope)
        if res:
            return res[:k]
        # Documented keyword fallback (not native): open the scope entity and rank its observations with BM25 in the harness.
        txt, _ = self.rpc.tool("open_nodes", {"names": [scope]})
        obs = self._parse(txt, scope)
        return bm25_rank(query, obs, k)
    def close(self):
        self.rpc.close()
    def kill(self):
        self.rpc.kill()
    def rss_kb(self):
        return self.rpc.rss_kb()
    def disk_bytes(self):
        return dir_size(self.file) if os.path.exists(self.file) else 0
    def footprint_bytes(self):
        return dir_size(os.path.join(BENCH, "npm-comp/node_modules")) + os.path.getsize(os.path.realpath(shutil.which("node")))

_TOK = re.compile(r"[a-z0-9]+")
STOP = set("a an the and or of to in on at for with is are was were be been i you he she it we they my your his her its our their me him us them this that these those what when where who whom which why how did do does have has had will would can could should about from by as if so than then there here not no yes do did".split())
def toks(s):
    return [t for t in _TOK.findall(s.lower()) if t not in STOP]

def bm25_rank(query, docs, k, k1=1.2, b=0.75):
    if not docs:
        return []
    D = [toks(d["text"]) for d in docs]
    avg = sum(len(d) for d in D) / len(D) or 1
    df = {}
    for d in D:
        for t in set(d):
            df[t] = df.get(t, 0) + 1
    q = toks(query)
    N = len(D)
    scored = []
    for i, d in enumerate(D):
        s = 0.0
        tf = {}
        for t in d:
            tf[t] = tf.get(t, 0) + 1
        for t in q:
            if t in tf:
                idf = math.log(1 + (N - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * tf[t] * (k1 + 1) / (tf[t] + k1 * (1 - b + b * len(d) / avg))
        scored.append((s, i))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [docs[i] for s, i in scored[:k] if s > 0] or [docs[i] for s, i in scored[:k]]

def cosine(a, b):
    num = sum(x*y for x, y in zip(a, b))
    da = math.sqrt(sum(x*x for x in a)); db = math.sqrt(sum(y*y for y in b))
    return num / (da * db) if da and db else 0.0

class SqliteBaseline:
    """SQLite FTS5 (BM25) + brute-force cosine over stored vectors (sqlite-vec not required), fused with RRF."""
    name = "sqlite-fts5-vector"
    in_process = True
    def __init__(self, workdir, use_vectors=False):
        self.path = os.path.join(workdir, "baseline.sqlite")
        self.use_vectors = use_vectors
    def start(self):
        self.db = sqlite3.connect(self.path)
        self.db.execute("create table if not exists mem(rowid integer primary key, scope text, mid text, text text, vec text)")
        self.db.execute("create virtual table if not exists mem_fts using fts5(text, content='mem', content_rowid='rowid')")
        self.db.commit()
    def ping(self):
        self.db.execute("select 1").fetchone()
    def add(self, scope, items):
        for it in items:
            cur = self.db.execute("insert into mem(scope, mid, text, vec) values (?,?,?,?)", (scope, it["id"], it["text"], json.dumps(it["vector"]) if it.get("vector") is not None else None))
            self.db.execute("insert into mem_fts(rowid, text) values (?,?)", (cur.lastrowid, " ".join(toks(it["text"]))))
        self.db.commit()
    def search(self, scope, query, k, qvec=None):
        q = toks(query)
        lex = []
        if q:
            expr = " OR ".join('"%s"' % t for t in q)
            lex = self.db.execute("select m.mid, m.text from mem_fts f join mem m on m.rowid=f.rowid where mem_fts match ? and m.scope=? order by bm25(mem_fts) limit ?", (expr, scope, max(k*3, 30))).fetchall()
        ranks = {}
        docs = {}
        for r, (mid, text) in enumerate(lex):
            ranks[mid] = ranks.get(mid, 0) + 1/(60 + r + 1); docs[mid] = text
        if qvec is not None:
            rows = self.db.execute("select mid, text, vec from mem where scope=? and vec is not null", (scope,)).fetchall()
            vs = sorted(((cosine(qvec, json.loads(v)), mid, text) for mid, text, v in rows), key=lambda x: -x[0])[:max(k*3, 30)]
            for r, (s, mid, text) in enumerate(vs):
                ranks[mid] = ranks.get(mid, 0) + 1/(60 + r + 1); docs[mid] = text
        order = sorted(ranks, key=lambda m: -ranks[m])[:k]
        return [{"id": m, "text": docs[m]} for m in order]
    def close(self):
        self.db.commit(); self.db.close()
    def kill(self):
        # simulate crash: drop the connection without closing cleanly
        try:
            os.close(self.db.connection if hasattr(self.db, "connection") else -1)
        except Exception:
            pass
        self.db = None
    def rss_kb(self):
        return None
    def disk_bytes(self):
        return dir_size(self.path)
    def footprint_bytes(self):
        return dir_size("/usr/lib/python3.13") + os.path.getsize(os.path.realpath(sys.executable))

OPENROUTER = "https://openrouter.ai/api/v1"

class Mem0:
    """Mem0 OSS. infer=False stores raw items (no LLM extraction) with OpenAI-compatible embeddings via OpenRouter,
    or a deterministic local hashing embedder in the embedding-free track."""
    name = "mem0-oss"
    in_process = True
    def __init__(self, workdir, use_vectors=False):
        self.dir = workdir
        self.use_vectors = use_vectors
    def start(self):
        os.environ.setdefault("MEM0_TELEMETRY", "False")
        from mem0 import Memory
        if self.use_vectors:
            embedder = {"provider": "openai", "config": {"model": "openai/text-embedding-3-small", "api_key": os.environ["DT_DEMO_OPENROUTER_KEY"], "openai_base_url": OPENROUTER}}
            dims = 1536
        else:
            embedder = {"provider": "langchain", "config": {"model": HashEmbeddings()}}
            dims = 256
        cfg = {"vector_store": {"provider": "qdrant", "config": {"path": os.path.join(self.dir, "mem0-qdrant"), "on_disk": True, "embedding_model_dims": dims}},
               "embedder": embedder, "llm": {"provider": "openai", "config": {"api_key": "unused"}},
               "history_db_path": os.path.join(self.dir, "mem0-history.db")}
        self.m = Memory.from_config(cfg)
    def ping(self):
        pass
    def add(self, scope, items):
        for it in items:
            self.m.add(it["text"], user_id=scope, infer=False, metadata={"mid": it["id"]})
    def search(self, scope, query, k, qvec=None):
        r = self.m.search(query, filters={"user_id": scope}, top_k=k, threshold=0.0)
        res = r.get("results", r) if isinstance(r, dict) else r
        return [{"id": (x.get("metadata") or {}).get("mid", x.get("id")), "text": x.get("memory", "")} for x in res][:k]
    def close(self):
        try:
            self.m.vector_store.client.close()
        except Exception:
            pass
    def kill(self):
        self.close()
    def rss_kb(self):
        return None
    def disk_bytes(self):
        return dir_size(os.path.join(self.dir, "mem0-qdrant")) + dir_size(os.path.join(self.dir, "mem0-history.db"))
    def footprint_bytes(self):
        sp = os.path.join(BENCH, ".venv-comp/lib/python3.13/site-packages")
        return sum(dir_size(os.path.join(sp, p)) for p in os.listdir(sp) if p.split("-")[0].lower() in ("mem0", "mem0ai", "qdrant_client", "numpy", "openai", "grpc", "sqlalchemy", "posthog", "httpx", "pydantic"))

try:
    from langchain_core.embeddings import Embeddings as _LCEmb
except Exception:
    _LCEmb = object

class HashEmbeddings(_LCEmb):
    """Deterministic local hashing bag-of-words embedder (no network) for Mem0's embedding-free track."""
    dims = 256
    def _e(self, text):
        import hashlib
        v = [0.0]*self.dims
        for t in toks(text):
            h = int.from_bytes(hashlib.blake2b(t.encode(), digest_size=4).digest(), "little")
            v[h % self.dims] += 1.0 if (h >> 31) & 1 else -1.0
        n = math.sqrt(sum(x*x for x in v)) or 1.0
        return [x/n for x in v]
    def embed_documents(self, texts):
        return [self._e(t) for t in texts]
    def embed_query(self, text):
        return self._e(text)

class LangMem:
    """LangGraph InMemoryStore with semantic index (LangMem's storage layer). Vectors: shared OpenRouter embeddings or local hashing."""
    name = "langmem-langgraph-store"
    in_process = True
    def __init__(self, workdir, use_vectors=False):
        self.dir = workdir
        self.path = os.path.join(workdir, "langmem-store.json")
        self.use_vectors = use_vectors
        self.cache = {}
    def start(self):
        from langgraph.store.memory import InMemoryStore
        emb = SharedEmbeddings(self.use_vectors, self.cache)
        self.s = InMemoryStore(index={"dims": emb.dims, "embed": emb})
        if os.path.exists(self.path):
            for ns, key, val in json.load(open(self.path)):
                self.s.put(tuple(ns), key, val)
    def ping(self):
        pass
    def add(self, scope, items):
        for it in items:
            self.s.put(("bench", scope), it["id"], {"text": it["text"], "mid": it["id"]})
    def search(self, scope, query, k, qvec=None):
        res = self.s.search(("bench", scope), query=query, limit=k)
        return [{"id": x.value.get("mid", x.key), "text": x.value.get("text", "")} for x in res]
    def _dump(self):
        out = []
        for ns in self.s.list_namespaces():
            for it in self.s.search(ns, limit=1_000_000):
                out.append([list(ns), it.key, it.value])
        json.dump(out, open(self.path, "w"))
    def close(self):
        self._dump()
    def kill(self):
        pass  # in-memory store: nothing persisted unless dumped
    def rss_kb(self):
        return None
    def disk_bytes(self):
        return dir_size(self.path) if os.path.exists(self.path) else 0
    def footprint_bytes(self):
        sp = os.path.join(BENCH, ".venv-comp/lib/python3.13/site-packages")
        return sum(dir_size(os.path.join(sp, p)) for p in os.listdir(sp) if p.split("-")[0].lower() in ("langmem", "langgraph", "langchain", "langchain_core", "langsmith"))

class SharedEmbeddings:
    def __init__(self, use_vectors, cache):
        self.use_vectors = use_vectors
        self.cache = cache
        self.dims = 1536 if use_vectors else 256
        self.h = HashEmbeddings()
    def _many(self, texts):
        if not self.use_vectors:
            return [self.h._e(t) for t in texts]
        from embed_cache import embed_many
        return embed_many(texts)
    def embed_documents(self, texts):
        return self._many(list(texts))
    def embed_query(self, text):
        return self._many([text])[0]
    def __call__(self, texts):
        return self._many(list(texts))

SYSTEMS = {"bbb": BBB, "official": OfficialMemory, "sqlite": SqliteBaseline, "mem0": Mem0, "langmem": LangMem}
