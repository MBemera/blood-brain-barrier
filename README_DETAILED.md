# Blood Brain Barrier (`bbb`)

**Blood Brain Barrier** is a dynamic agent-memory protocol and single-binary engine written in **Blood 0.0.19**. It provides four-tier temporal memory, contradiction-aware superseding, deterministic decay and consolidation, hybrid retrieval with token-budget packing, a JSON-RPC 2.0 core, an MCP server (including a drop-in `@modelcontextprotocol/server-memory` shim), a Streamable HTTP + REST server, a CLI, and a C shared library (`libbbb.so`).

---

## Architecture & Design

### Swappable Services (`needs` / `provide` / `layer`)
All core subsystems are defined as Blood algebraic effect services in `app/services.blood`:
- **`bbb.Storage`**:
  - `Storage.Kv(dir)` (`app/storage.blood`): Persistent LSM/WAL store backed by `pkg/kv` using linear `KvDb` handles (closed via `defer` + `Shared.release_mutex_with`) and MVCC snapshots (`snapshot`, `get_at`, `scan_at`).
  - `Storage.Memory`: In-memory `Map`-backed fake used in deterministic unit tests.
- **`std.sys.Clock`**: Real wall-clock in production; swapped with `std.sys.Clock.Fixed` and `std.sys.Clock.Test` in tests.
- **`bbb.DecayPolicy`**: `DecayPolicy.Standard` (7-day half-life) and `DecayPolicy.Exponential(half_life_ms)` scoring recency, access count, confidence, and tier weight.
- **`bbb.WritePolicy`**: `WritePolicy.Standard` detecting contradictions (same exact scope + non-empty subject & predicate + different object) and episodic-to-semantic promotion thresholds.
- **`bbb.Ranker`**: `Ranker.Hybrid` (`app/retrieval.blood`) combining Okapi BM25, `pkg/fuzzy` subsequence matching, `pkg/graph` 1-hop entity expansion, and optional cosine similarity over caller-supplied vectors via Reciprocal Rank Fusion (RRF, `k=60`), weighted by decay score.
- **`bbb.Embedder`**: Defaults to `Embedder.None` (no network calls). Callers may supply vectors directly via `embedding` / `query_vector`, or swap in a custom `Embedder` layer.

### Four-Tier Dynamic Memory & Temporal Validity
- **Working**: Bounded LRU cache with per-entry/default TTL via `pkg/cache` (`Cache<str, MemoryRecord>`).
- **Episodic**: Append-only observations persisted in `Storage`.
- **Semantic**: Structured facts, entities, and directed relations persisted in `Storage` and indexed into `pkg/graph` (`DiGraph<str, str>`).
- **Procedural**: Durable rules and skills persisted in `Storage` with higher decay retention.
- **Record IDs & Merkle History**: Every record ID is a 64-char hex **BLAKE3** content hash (`std.hash.Blake3`). Persistent record IDs are hashed into an RFC 6962 / BLAKE3 Merkle root (`pkg/merkle`).
- **Temporal Validity**: Every record carries `valid_from`, `valid_to` (`None` = active), `observed_at`, `superseded_by`, `source`, and `confidence`. Contradictions and explicit `supersede` calls close the superseded record at the incoming record's `valid_from` (clamped `>= old.valid_from`) and link `superseded_by` without deleting history. Out-of-order writes whose `valid_from` predates an existing conflicting fact are stored already closed (`valid_to = next.valid_from`, `superseded_by = next.id`) while leaving the newer fact active. `as_of` recalls return the exact state valid at that timestamp.
- **Token-Budget Packing**: `recall` estimates tokens at ~4 characters/token (`(len + 3) / 4`), packs results within `token_budget`, reports `tokens_used` and `truncated`, and attaches full `provenance` with per-signal score breakdowns.

---

## Building

```bash
./build.sh
```

This produces:
- `bin/blood-brain-barrier` (stripped release executable, `--opt z --lto thin`)
- `bin/bbb` (symlink to `bin/blood-brain-barrier`)
- `bin/libbbb.so` (C ABI shared library) + `bin/bbb.h` (auto-generated C header)

---

## Data Directory

Resolved in order:
1. `--data DIR` flag
2. `BBB_DATA` environment variable
3. `~/.blood-brain-barrier`

---

## Usage by Transport

### 1. CLI (JSON output)

```bash
./bin/bbb --version
./bin/bbb --data /tmp/bbb-demo observe "User prefers concise diffs" --agent a1 --project repo
./bin/bbb --data /tmp/bbb-demo remember "Alice lives in Sydney" --subject Alice --predicate lives_in --object Sydney --user u1
./bin/bbb --data /tmp/bbb-demo remember "Alice lives in Melbourne" --subject Alice --predicate lives_in --object Melbourne --user u1
./bin/bbb --data /tmp/bbb-demo recall "Alice lives" --user u1 --limit 5 --budget 200
./bin/bbb --data /tmp/bbb-demo history Alice --user u1
./bin/bbb --data /tmp/bbb-demo consolidate --project repo
./bin/bbb --data /tmp/bbb-demo stats
./bin/bbb --data /tmp/bbb-demo export > backup.json
./bin/bbb --data /tmp/bbb-demo import backup.json
```

### 2. MCP over stdio (`bbb mcp`)

Newline-delimited JSON-RPC 2.0 on stdin/stdout (stdout is strictly reserved for JSON-RPC replies; diagnostics go to stderr). Supports **both**:
- **Legacy handshake**: `initialize` (replies with `protocolVersion: "2025-06-18"`, `capabilities.tools`, `serverInfo`) + `notifications/initialized`
- **Stateless `_meta` style**: `tools/list` and `tools/call` work directly without a prior `initialize`, accepting optional `params._meta`

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"client","version":"1.0"}}}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{"_meta":{"protocolVersion":"2025-06-18"}}}' \
  | ./bin/bbb --data /tmp/bbb-mcp mcp
```

#### Exposed MCP Tools
- **Native BBB tools**: `bbb_observe`, `bbb_remember`, `bbb_recall`, `bbb_supersede`, `bbb_forget`, `bbb_history`, `bbb_consolidate`
- **Drop-in `@modelcontextprotocol/server-memory` shim**: `create_entities`, `create_relations`, `add_observations`, `delete_entities`, `delete_observations`, `delete_relations`, `read_graph`, `search_nodes`, `open_nodes`

### 3. Streamable HTTP MCP + REST (`bbb serve --http`) & Unix Socket (`bbb serve --unix`)

```bash
./bin/bbb --data /tmp/bbb-http serve --http 127.0.0.1:8787
./bin/bbb --data /tmp/bbb-unix serve --unix /tmp/bbb.sock
```

HTTP endpoints:
- `POST /mcp` — Streamable HTTP MCP JSON-RPC 2.0 endpoint (`200 OK` with JSON reply; `202 Accepted` for notifications)
- `GET /health` — Health check
- `GET /v1/stats` — Engine stats + Merkle root
- `POST /v1/observe`, `/v1/remember`, `/v1/recall`, `/v1/supersede`, `/v1/forget`, `/v1/consolidate`, `/v1/history`, `/v1/export`, `/v1/import`

Unix socket (`--unix /path.sock`):
- Speaks newline-delimited JSON-RPC 2.0 over `AF_UNIX` `SOCK_STREAM` using the exact same JSON-RPC + MCP core as `bbb mcp` (notifications produce no reply line).

### 4. JSON-RPC 2.0 Core Methods

Available via `bbb rpc <json>`, `bbb mcp`, `POST /mcp`, and `libbbb.so`:
- `memory.observe`, `memory.remember`, `memory.recall`, `memory.supersede`, `memory.forget`, `memory.consolidate`, `memory.history`, `memory.export`, `memory.import`, `bbb.stats`
- `initialize`, `ping`, `tools/list`, `tools/call`, `notifications/initialized`

### 5. C Library (`bin/libbbb.so` + Python `ctypes`)

Exported C ABI symbols (`app/capi.blood`, header in `bin/bbb.h`):
- `uint64_t bbb_open(const uint8_t *dir_ptr, size_t dir_len)`
- `uint8_t *bbb_call(uint64_t handle, const uint8_t *req_ptr, size_t req_len, uint64_t *out_len)`
- `void bbb_free(uint8_t *ptr)`
- `void bbb_close(uint64_t handle)`

Run the Python smoke test:
```bash
python3 scripts/capi_smoke.py
```

---

## Testing

```bash
blood check
blood test
blood lint
scripts/smoke.sh
python3 scripts/capi_smoke.py
```

---

## Caveats

- **Pre-alpha Blood 0.0.19**: `std.hash` BLAKE3 and `pkg/merkle` are pre-alpha and unaudited; do not use for cryptographic security guarantees in production.
- **Server concurrency**: `bbb serve --http` and `bbb serve --unix` handle connections sequentially (keeping the Blood effect row intact without unsafe globals).
- **C API handle lifecycle**: `bbb_call` opens the `Storage.Kv` handle for the duration of each call and closes `KvDb` cleanly before returning, avoiding process-global mutable state while guaranteeing WAL durability across calls; high-throughput embedded callers should prefer persistent `bbb mcp` or `bbb serve --http` if sub-millisecond per-call latency is required.
- **Working tier persistence**: By design, `Tier.Working` lives in the bounded in-process `pkg/cache` with TTL and is not persisted across process restarts (unlike `Episodic`, `Semantic`, and `Procedural`).
