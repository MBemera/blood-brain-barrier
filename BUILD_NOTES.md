# Build Notes — Blood Brain Barrier (`bbb`)

## Environment
- Compiler: `blood 0.0.19 (#5e13f0cd, store vintage #c0ae8ad1)`
- Linker/CC: `~/.blood/bin/blood-cc-lld`
- Workspace: `.`

## Source Layout
- `app/types.blood` — Core data model (`Tier`, `Scope`, `MemoryRecord`, `WriteInput`, `RecallQuery`, `Provenance`, `BbbError`, BLAKE3 ID hashing, token estimation)
- `app/services.blood` — Swappable algebraic effect services (`Storage`, `DecayPolicy`, `WritePolicy`, `Ranker`, `Embedder`)
- `app/storage.blood` — `Storage.Memory` fake layer + `Storage.Kv(dir)` persistent WAL/MVCC layer (`pkg/kv`)
- `app/decay.blood` — Exponential decay (`DecayPolicy.Standard`, `DecayPolicy.Exponential`) and contradiction/promotion policy (`WritePolicy.Standard`)
- `app/retrieval.blood` — Hybrid retrieval (`Ranker.Hybrid`): Okapi BM25 with English stopword filtering, light stemming, and raw-term fallback; score-magnitude-preserving fusion with `pkg/graph` expansion, optional cosine similarity, typo-fallback `pkg/fuzzy`, optional 1-hop chronological neighbor expansion (`expand_neighbors`), and bounded +/-2% decay tie-breaking
- `app/engine.blood` — Four-tier `MemoryEngine` (`pkg/cache` working tier, `pkg/graph` semantic graph, `pkg/merkle` BLAKE3 Merkle history, temporal `as_of`, superseding, consolidation, export/import, stats, opt-in recall `reinforce`)
- `app/mcp_shim.blood` — Drop-in `@modelcontextprotocol/server-memory` tool shim (`create_entities`, `create_relations`, `add_observations`, `delete_entities`, `delete_observations`, `delete_relations`, `read_graph`, `search_nodes`, `open_nodes`)
- `app/rpc.blood` — Unified JSON-RPC 2.0 + MCP core (`pkg/jsonrpc`) supporting legacy `initialize` and stateless `params._meta`
- `app/stdio.blood` — Newline-delimited JSON-RPC stdio transport (`bbb mcp`)
- `app/http_server.blood` — Streamable HTTP MCP (`/mcp`) + REST (`/v1/*`, `/health`) transport (`bbb serve --http`)
- `app/unix_server.blood` — Newline-delimited JSON-RPC 2.0 Unix domain socket transport (`bbb serve --unix /path.sock`)
- `app/capi.blood` — C ABI exports (`bbb_open`, `bbb_call`, `bbb_free`, `bbb_close`) for `libbbb.so`
- `app/main.blood` — CLI entrypoint, data directory resolution, and service wiring
- `app/bbb_tests.blood` — Unit, integration, property (`std.Tape`), and deterministic concurrency (`Tasks.Deterministic` + `SimClock`) test suite (15 tests)
- `build.sh` — Release build script for `bin/blood-brain-barrier`, `bin/bbb`, `bin/libbbb.so`, `bin/bbb.h`
- `scripts/smoke.sh` — End-to-end CLI, MCP stdio, and Streamable HTTP + REST smoke test
- `scripts/capi_smoke.py` — Python `ctypes` smoke test for `bin/libbbb.so`

## Verification Commands & Results

All final gate commands pass cleanly:

```bash
export PATH=~/.blood/bin:$PATH BLOOD_CC=~/.blood/bin/blood-cc-lld
blood check
blood test
blood lint
./build.sh
scripts/smoke.sh
python3 scripts/capi_smoke.py
```

- `blood check`: `ok: check` (0 errors)
- `blood test`: `ok listed=0 picked=15 executed=15 passed=15 failed=0 skipped=0 refused=0`
  1. `four tiers and working cache TTL + capacity`
  2. `temporal as_of queries and superseding contradictions`
  3. `temporal backdated valid_from, out-of-order writes, and consolidation closures`
  4. `decay monotonicity and consolidation determinism`
  5. `BM25 ranking sanity, fuzzy, graph expansion, cosine, and token budget`
  6. `JSON-RPC errors, notifications, scopes, and export/import`
  7. `MCP legacy initialize handshake, stateless _meta, and server-memory shim`
  8. `KV WAL persistence and recovery across reopen`
  9. `HTTP router dispatch for /health, /mcp, and /v1/* REST endpoints`
  10. `property: temporal exclusivity and monotonic history` (`(seed: u64, mut random: std.Tape)` on VM)
  11. `property: decay score monotonicity and bounds` (`(seed: u64, mut random: std.Tape)` on VM)
  12. `deterministic concurrency under Tasks.Deterministic and SimClock` (`std.tasks.Tasks.Deterministic` + `std.tasks.SimClock` on VM with `Shared<Mutex<MemoryEngine>>`)
  13. `unix socket newline-delimited JSON-RPC transport`
  14. `regression: recall ranking is identical before and after unrelated recalls`
  15. `lexical stopwords, raw-term fallback, light stemming, and neighbor expansion`
- `blood lint app/`: `ok: 0 lint findings`
- `./build.sh`:
  - `bin/blood-brain-barrier`: stripped native binary
  - `bin/bbb`: symlink -> `blood-brain-barrier`
  - `bin/libbbb.so`: stripped C shared library + `bin/bbb.h`
- `scripts/smoke.sh`: `ALL PASSED` (CLI, MCP stdio legacy + `_meta` + shim, Streamable HTTP `/mcp` + REST `/v1/recall`, Unix domain socket `bbb serve --unix`)
- `python3 scripts/capi_smoke.py`: `capi_smoke OK`

## Retrieval Quality Benchmarks (Before vs. After)

Measured via `cd bench && python3 run_retrieval.py --system bbb --dataset <locomo|lme>` (embedding-free `novec` track):

### LoCoMo (1,982 scored questions across 10 conversations)

| System / Version | Recall@5 | Recall@10 | Recall@20 | MRR | Recall p50 (ms) | Disk Total |
|---|---:|---:|---:|---:|---:|---:|
| SQLite FTS5 BM25 baseline | 0.5208 | 0.5856 | 0.6550 | 0.4261 | 0.74 | 2.1 MB |
| BBB (before) | 0.2149 | 0.3974 | 0.5720 | 0.1490 | 7.73 | 33.0 MB |
| BBB (after, `expand_neighbors: false`) | 0.5407 | 0.6184 | 0.6809 | 0.4528 | 3.94 | 4.2 MB |
| **BBB (after, default `expand_neighbors: true`)** | **0.5653** | **0.6534** | **0.7232** | **0.4690** | **4.14** | **4.2 MB** |

### LongMemEval-S (30-question stratified slice)

| System / Version | Recall@5 | Recall@10 | Recall@20 | MRR | Recall p50 (ms) | Disk Total |
|---|---:|---:|---:|---:|---:|---:|
| SQLite FTS5 BM25 baseline | 0.8961 | 0.9417 | 0.9833 | 0.9524 | 1.08 | 29.5 MB |
| BBB (before) | 0.6217 | 0.9156 | 0.9722 | 0.4815 | 21.34 | 25.5 MB |
| BBB (after, `expand_neighbors: false`) | 0.9544 | 0.9833 | 0.9833 | 0.9667 | 11.49 | 24.1 MB |
| **BBB (after, default `expand_neighbors: true`)** | **0.9544** | **0.9656** | **0.9656** | **0.9667** | **11.35** | **24.1 MB** |

## Notes & Remaining Limitations
- `bbb serve --http` and `bbb serve --unix` accept and process connections sequentially.
- `pkg/verify` full state-space model exploration is not used; property tests use Blood's native `test "..." (seed: u64, mut random: std.Tape)` runner on the VM (verified with default 8 seeds and 32-seed sweeps).
