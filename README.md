# Blood Brain Barrier (`bbb`)

Blood Brain Barrier (`bbb`) is a local-first memory store for AI agents, written in [Blood](https://github.com/anomalyco/blood) 0.0.19. It builds to a single ~1.67 MB native binary that runs as an MCP server or CLI, plus a C shared library (`libbbb.so`).

## Stats

Benchmarked against SQLite FTS5, `@modelcontextprotocol/server-memory` 2.2.4, Mem0 OSS 2.2.1 and LangMem 0.0.30, on one Linux machine. Full method and caveats: [BENCHMARK_REPORT.md](BENCHMARK_REPORT.md). Raw outputs: [bench/results](bench/results/).

**System metrics** (1,000 turns ingested, 200 recalls, no vectors):

| | BBB | SQLite FTS5 | MCP + BM25 | Mem0 | LangMem |
|---|---:|---:|---:|---:|---:|
| Cold start | 4.98 ms | 1.85 ms | 152.26 ms | 1206.94 ms | 2.05 ms |
| Ingest p50 / p95 | 0.47 / 0.85 ms | 0.39 / 0.62 ms | 2.37 / 4.04 ms | 1.45 / 1.95 ms | 0.05 / 0.09 ms |
| Recall p50 / p95 | 5.85 / 8.16 ms | 0.56 / 0.89 ms | 16.67 / 21.01 ms | 17.19 / 17.62 ms | 3.84 / 4.10 ms |
| Writes kept after crash | 200/200 | 200/200 | 200/200 | 200/200 | 0/200 |
| Temporal `as_of` queries | 310/310 | no | no | no | no |

BBB's stripped executable is 1.67 MB and its server process peaked at 7.8 MiB RSS. Startup is the median time to first ping over seven starts (SQLite ran in-process inside Python, while BBB and the official MCP server ran as separate processes). Process-tree RAM and install footprint are omitted from the table because [`ru_maxrss`](bench/run_system.py#L67-L78) does not measure the combined peak of harness plus server, and install sizes count different dependencies across systems.

**Retrieval** (Recall@10 / MRR):

| | BBB | SQLite FTS5 | MCP + BM25 | Mem0 | LangMem |
|---|---:|---:|---:|---:|---:|
| LoCoMo, no vectors | **0.658 / 0.466** | 0.586 / 0.426 | 0.588 / 0.428 | 0.501 / 0.373 | 0.313 / 0.202 |
| LoCoMo, with vectors | **0.744 / 0.523** | 0.659 / 0.484 | n/a | 0.712 / 0.529 | 0.690 / 0.489 |
| LongMemEval (30 Qs), no vectors | **0.966 / 0.983** | 0.942 / 0.952 | 0.942 / 0.950 | 0.947 / 0.933 | 0.821 / 0.716 |
| LongMemEval (30 Qs), with vectors | 0.966 / 0.983 | 0.972 / 0.950 | n/a | 0.972 / 0.983 | **0.977 / 0.983** |

**Answer quality** (60 questions answered by an LLM from retrieved memories, then graded by the same LLM):

| | BBB | SQLite FTS5 | MCP + BM25 | Mem0 | LangMem |
|---|---:|---:|---:|---:|---:|
| No vectors | 33/60 | 30/60 | 32/60 | 31/60 | 19/60 |
| With vectors | 33/60 | 35/60 | n/a | 35/60 | 35/60 |

Caveats:

- The 60-question test is small (one question is 1.7 points) and uses the same model to answer and grade. BBB scored 33/60 on both tracks, so its retrieval gain did not translate into a higher answer score; this sample is too small to establish a clear winner.
- LoCoMo scores individual turns (1,982 scored questions). LongMemEval-S scores distinct sessions on a 30-question subset of 500, and a retrieved session can contain many turns.
- The official MCP memory server 2.2.4 returned no matching observations for the full questions, so the harness ranked observations with BM25 as a fallback.
- Mem0 OSS 2.2.1 ran with `infer=False` (raw turns stored, no LLM fact extraction) and without spaCy lemmatisation. LangMem 0.0.30 used LangGraph's in-memory store. Both used local hashing in the no-vectors track.
- SQLite had faster local recall without vectors (0.56 ms vs 5.85 ms), and Mem0 had slightly higher vector MRR on LoCoMo (0.529 vs 0.523).
- Crash recovery tested process kill on 200 acknowledged writes (verified across three extra runs for every ID and text); power loss and interrupted writes are untested. Temporal `as_of` passed 310/310 checks, including 30 repeating three out-of-order assertions ten times; only BBB ran this suite.

**Reproduction checks** (separate Linux build of [`7f0c769`](https://github.com/MBemera/blood-brain-barrier/tree/7f0c7699b4c648942e4f66367451fbb30a8b0be9) with Blood 0.0.19 and Clang 19):

| Measurement | Original run | Fresh build |
|---|---:|---:|
| Stripped executable | 1,671,160 bytes | 1,672,760 bytes |
| Median startup | 4.98 ms | 2.17 ms |
| Server peak RSS | 7.83 MiB | 6.87 MiB |
| Median ingest / recall | 0.47 / 5.85 ms | 0.88 / 9.56 ms |
| BBB LoCoMo Recall@10, no vectors | 65.79% | 65.08% and 65.78% |
| SQLite LoCoMo Recall@10, no vectors | 58.56% | 58.56% |
| BBB LongMemEval-S Recall@10, no vectors | 96.56% | 97.67% |

- The two fresh BBB LoCoMo runs differed on 121 questions because [ranking](app/retrieval.blood#L553-L568) breaks ties with observation timestamps and record IDs and the harness does not fix the clock. For LongMemEval-S, the public cleaned dataset yielded 14,859 turns vs 14,883 originally, so the inputs differed.
- Rescoring saved rankings against public evidence labels matched all 18,108 scored rows across 18 files, and recounting judge verdicts matched the answer totals (reusing stored vector rankings and verdicts; no fresh embeddings or grades).
- CLI, MCP stdio, HTTP, REST and C library smoke checks passed. `blood test` passed 14/15 in the review environment, which blocked Unix domain socket creation.

## How it's better

- Small single binary: ~1.67 MB, no Python or Node runtime needed.
- Fast start and low memory: 2.2–5.0 ms cold start and 6.9–7.8 MiB peak server RSS.
- Durable across process kills: 200/200 acknowledged writes survived (LangMem's in-memory store kept 0/200).
- Highest LoCoMo Recall@10 of the configurations tested, both without vectors (0.658) and with vectors (0.744).
- Temporal `as_of` queries: ask which facts were valid at a given time (310/310 checks; none of the other systems had this).

## What it isn't

- Not a drop-in replacement for `@modelcontextprotocol/server-memory` when multiple relationships with the same subject and predicate must stay active. BBB can treat them as conflicting facts (e.g. `create_relations` acknowledged both "Alice knows Bob" and "Alice knows Carol", but `read_graph` returned only the latter). Avoid the [compatibility shim](app/mcp_shim.blood) for multi-valued graph relations.
- Not a hosted or cloud, multi-user memory service. It runs locally and stores data on disk.
- Not an LLM fact-extraction pipeline like Mem0 with `infer=True`. It stores what you give it.
- Not a clear winner on answer quality. On the 60-question test it scored 33/60 on both tracks vs 35/60 for SQLite, Mem0 and LangMem with vectors.
- Not built on a stable language. Blood 0.0.19 is pre-alpha, so expect breaking changes.

## How to use

Install Clang 16 or newer and Blood 0.0.19, then build:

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

1. Make sure Clang 16+ is installed, then install Blood 0.0.19:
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
