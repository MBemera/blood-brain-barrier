# Blood Brain Barrier (`bbb`)

Blood Brain Barrier (`bbb`) is a local-first memory store for AI agents, written in [Blood](https://github.com/anomalyco/blood) 0.0.19. It builds to a single ~1.67 MB native binary that runs as an MCP server or CLI, plus a C shared library (`libbbb.so`).

## Stats

Benchmarked against SQLite FTS5, the official `@modelcontextprotocol/server-memory` 2.2.4, Mem0 OSS 2.2.1 and LangMem 0.0.30, on one Linux machine. Full method and caveats: [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md).

**System metrics** (1,000 turns ingested, 200 recalls, no vectors):

| | BBB | SQLite FTS5 | Official MCP | Mem0 | LangMem |
|---|---:|---:|---:|---:|---:|
| Install footprint | 1.67 MB | 32.44 MB | 19.24 MB | 98.43 MB | 15.64 MB |
| Cold start | 4.98 ms | 1.85 ms | 152.26 ms | 1206.94 ms | 2.05 ms |
| Peak RAM, process tree | 32.0 MB | 32.0 MB | 274.0 MB | 184.5 MB | 68.2 MB |
| Ingest p50 / p95 | 0.47 / 0.85 ms | 0.39 / 0.62 ms | 2.37 / 4.04 ms | 1.45 / 1.95 ms | 0.05 / 0.09 ms |
| Recall p50 / p95 | 5.85 / 8.16 ms | 0.56 / 0.89 ms | 16.67 / 21.01 ms | 17.19 / 17.62 ms | 3.84 / 4.10 ms |
| Writes kept after crash | 200/200 | 200/200 | 200/200 | 200/200 | 0/200 |
| Temporal `as_of` queries | 310/310 | no | no | no | no |

BBB's own server process peaked at 7.8 MB RAM; the 32.0 MB figure includes the Python harness that drove it.

**Retrieval** (Recall@10 / MRR):

| | BBB | SQLite FTS5 | Official MCP | Mem0 | LangMem |
|---|---:|---:|---:|---:|---:|
| LoCoMo, no vectors | **0.658 / 0.466** | 0.586 / 0.426 | 0.588 / 0.428 | 0.501 / 0.373 | 0.313 / 0.202 |
| LoCoMo, with vectors | **0.744 / 0.523** | 0.659 / 0.484 | n/a | 0.712 / 0.529 | 0.690 / 0.489 |
| LongMemEval (30 Qs), no vectors | **0.966 / 0.983** | 0.942 / 0.952 | 0.942 / 0.950 | 0.947 / 0.933 | 0.821 / 0.716 |
| LongMemEval (30 Qs), with vectors | 0.966 / 0.983 | 0.972 / 0.950 | n/a | 0.972 / 0.983 | **0.977 / 0.983** |

**Answer quality** (60 questions answered by an LLM from retrieved memories, then graded by an LLM judge):

| | BBB | SQLite FTS5 | Official MCP | Mem0 | LangMem |
|---|---:|---:|---:|---:|---:|
| No vectors | **33/60** | 30/60 | 32/60 | 31/60 | 19/60 |
| With vectors | 33/60 | 35/60 | n/a | 35/60 | 35/60 |

Caveats:

- The 60-question test is small: one question is 1.7 points. With vectors, BBB (33/60) vs SQLite, Mem0 and LangMem (35/60) is effectively a tie. Adding vectors improved BBB's retrieval but did not raise its answer score.
- The official MCP server's own `search_nodes` returned 0 results for every benchmark question, so its scores come from a BM25 fallback added by the benchmark harness.
- Mem0 ran with `infer=False` (raw turns stored, no LLM fact extraction) and without its spaCy lemmatisation.
- Install footprint is measured differently for each system (BBB is just the binary; the others include Python or Node and their packages), so it is not like-for-like.
- LongMemEval used a 30-question slice. SQLite had faster recall than BBB (0.56 ms vs 5.85 ms).

## How it's better

- Small single binary: 1.67 MB, no Python or Node runtime needed.
- Fast start: 4.98 ms cold start.
- Low memory: 7.8 MB peak for the BBB server, compared with 274 MB for the official MCP server and 184.5 MB for Mem0's process tree.
- Durable: 200/200 writes survived a crash. LangMem's in-memory store kept 0/200.
- Best LoCoMo retrieval of the systems tested, both without vectors (0.658 Recall@10) and with vectors (0.744).
- Temporal `as_of` queries: ask what was known at a given time. It passed 310/310 checks. None of the other systems had this.

## What it isn't

- Not a hosted or cloud, multi-user memory service. It runs locally and stores data on disk.
- Not an LLM fact-extraction pipeline like Mem0 with `infer=True`. It stores what you give it.
- Not a clear winner on answer quality. With vectors it tied SQLite, Mem0 and LangMem on the 60-question test (33/60 vs 35/60).
- Not built on a stable language. Blood 0.0.19 is pre-alpha, so expect breaking changes.

## How to use

Install Blood 0.0.19, then build:

```sh
curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh && sh install.sh --version 0.0.19
export PATH="$HOME/.blood/bin:$PATH"
git clone https://github.com/MBemera/blood-brain-barrier.git
cd blood-brain-barrier
./build.sh
mkdir -p ~/.local/bin
install -m 755 bin/blood-brain-barrier ~/.local/bin/bbb
bbb --version
```

`build.sh` produces `bin/blood-brain-barrier` (also linked as `bin/bbb`), `bin/libbbb.so` and `bin/bbb.h`.

Data is stored in `~/.blood-brain-barrier` by default. Change it with `--data DIR` or the `BBB_DATA` environment variable.

**MCP server (stdio):**

```sh
bbb mcp
```

For example, in Claude Code:

```sh
claude mcp add bbb -- bbb mcp
```

Other MCP clients can use `"command": "bbb", "args": ["mcp"]`.

**CLI** (prints JSON):

```sh
bbb remember "Alice lives in Sydney" --subject Alice --predicate lives_in --object Sydney --user u1
bbb remember "Alice lives in Melbourne" --subject Alice --predicate lives_in --object Melbourne --user u1
bbb recall "Where does Alice live" --user u1 --limit 5
bbb recall "Alice lives" --user u1 --as-of MS      # MS = Unix time in milliseconds; returns what was valid then
bbb history Alice --user u1
bbb stats
```

The second `remember` contradicts the first, so the first is marked superseded but kept in history.

**Other ways to run it:**

```sh
bbb serve --http 127.0.0.1:8787     # MCP over HTTP at /mcp, REST API at /v1/*
bbb serve --unix /tmp/bbb.sock      # JSON-RPC over a Unix socket
```

**C library:** `bin/libbbb.so` exports `bbb_open`, `bbb_call`, `bbb_free` and `bbb_close` (see `bin/bbb.h`). `python3 scripts/capi_smoke.py` shows it called from Python.

More detail on every transport and the design is in [README_DETAILED.md](README_DETAILED.md). Tests: `blood test`, `scripts/smoke.sh`.

The benchmark datasets and embedding cache are not in the repo. The raw result files are in `bench/results/`.

## Give to your agent

```text
Install Blood Brain Barrier (bbb) on this machine:

1. Install Blood 0.0.19:
   curl -fsSLO https://github.com/anomalyco/blood/raw/HEAD/tools/install/install.sh && sh install.sh --version 0.0.19
   export PATH="$HOME/.blood/bin:$PATH"
   blood --version   (should print 0.0.19)

2. Clone and build:
   git clone https://github.com/MBemera/blood-brain-barrier.git
   cd blood-brain-barrier
   ./build.sh

3. Install:
   mkdir -p ~/.local/bin
   install -m 755 bin/blood-brain-barrier ~/.local/bin/bbb

4. Check it works:
   ~/.local/bin/bbb --version   (should print: blood-brain-barrier 0.1.0)
   ~/.local/bin/bbb --help

5. Register it as a local MCP server over stdio, using the full path:
   command: ~/.local/bin/bbb
   args: ["mcp"]
   Optional env: BBB_DATA=/path/to/data (default ~/.blood-brain-barrier)

Report back the version output and confirm the MCP server is registered.
```
