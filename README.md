# Blood Brain Barrier (`bbb`)

Blood Brain Barrier (`bbb`) is a local-first memory store for AI agents, written in [Blood](https://github.com/anomalyco/blood) 0.0.19. It builds to a single ~1.67 MB native binary that runs as an MCP server or CLI, plus a C shared library (`libbbb.so`).

BBB stores the memories you supply on local disk. It can search them without an embedding model and answer `as_of` queries about which facts were valid at a given time. The binary runs without Python or Node. Blood 0.0.19 is pre-alpha.

> [!WARNING]
> **MCP graph compatibility is partial.** BBB can treat two relationships with the same subject and predicate as conflicting facts. For example, `create_relations` acknowledged both “Alice knows Bob” and “Alice knows Carol”, but `read_graph` returned only the latter. Avoid using the [compatibility shim](app/mcp_shim.blood) as a replacement for `@modelcontextprotocol/server-memory` when multiple relationships must stay active.

## Benchmark results

On LoCoMo, BBB retrieved **65.8% of the labelled evidence in the top 10 results without vectors** and **74.4% with vectors**, averaged over 1,982 scored questions. Both were the highest Recall@10 among the configurations tested. Mem0 had the highest vector MRR, and SQLite was faster for local searches without vectors.

The tables below show the original Linux runs from [bench/results](bench/results/). See the [benchmark report](BENCHMARK_REPORT.md) for the methodology and the [reproduction checks](#reproduction-checks) for a separate build and reruns.

**Retrieval** (Recall@10 / MRR):

| | BBB | SQLite FTS5 | MCP + BM25 | Mem0 | LangMem |
|---|---:|---:|---:|---:|---:|
| LoCoMo, no vectors | **0.658 / 0.466** | 0.586 / 0.426 | 0.588 / 0.428 | 0.501 / 0.373 | 0.313 / 0.202 |
| LoCoMo, with vectors | **0.744 / 0.523** | 0.659 / 0.484 | n/a | 0.712 / 0.529 | 0.690 / 0.489 |
| LongMemEval (30 Qs), no vectors | **0.966 / 0.983** | 0.942 / 0.952 | 0.942 / 0.950 | 0.947 / 0.933 | 0.821 / 0.716 |
| LongMemEval (30 Qs), with vectors | 0.966 / 0.983 | 0.972 / 0.950 | n/a | 0.972 / 0.983 | **0.977 / 0.983** |

**Answer quality** (60 questions answered by an LLM from retrieved memories, then graded by an LLM judge):

| | BBB | SQLite FTS5 | MCP + BM25 | Mem0 | LangMem |
|---|---:|---:|---:|---:|---:|
| No vectors | 33/60 | 30/60 | 32/60 | 31/60 | 19/60 |
| With vectors | 33/60 | 35/60 | n/a | 35/60 | 35/60 |

The same model answered and graded the 60 questions. Each question changes accuracy by 1.7 percentage points. BBB scored 33/60 on both tracks, so the retrieval gain did not translate into a higher answer score. This sample is too small to establish a clear winner.

### What the comparisons cover

- LoCoMo scores individual turns. LongMemEval-S scores distinct sessions on a 30-question subset of 500. A retrieved session can contain many turns.
- The official MCP memory server 2.2.4 returned no matching observations for the full questions. The harness ranked observations with BM25 as a fallback.
- Mem0 OSS 2.2.1 stored raw turns with `infer=False` and ran without spaCy lemmatisation. LangMem 0.0.30 used LangGraph’s in-memory store. Both used local hashing in the “no vectors” track.

### System measurements

The original workload ingested 1,000 turns and ran 200 searches without vectors. Startup is the median time to first ping over seven starts. SQLite ran inside Python, while BBB and the official MCP server used separate processes.

| | BBB | SQLite FTS5 | MCP + BM25 | Mem0 | LangMem |
|---|---:|---:|---:|---:|---:|
| Cold start | 4.98 ms | 1.85 ms | 152.26 ms | 1206.94 ms | 2.05 ms |
| Ingest p50 / p95 | 0.47 / 0.85 ms | 0.39 / 0.62 ms | 2.37 / 4.04 ms | 1.45 / 1.95 ms | 0.05 / 0.09 ms |
| Recall p50 / p95 | 5.85 / 8.16 ms | 0.56 / 0.89 ms | 16.67 / 21.01 ms | 17.19 / 17.62 ms | 3.84 / 4.10 ms |

BBB’s stripped executable was 1.67 MB. Its server process peaked at 7.8 MiB RSS. The report’s “process tree” figures use [`ru_maxrss`](bench/run_system.py#L67-L78), which does not measure the combined peak of the harness and server. Installation sizes also count different dependencies across systems.

## Reproduction checks

A separate Linux build of [7f0c769](https://github.com/MBemera/blood-brain-barrier/tree/7f0c7699b4c648942e4f66367451fbb30a8b0be9) used Blood 0.0.19 and Clang 19.

| Measurement | Original run | Fresh build |
|---|---:|---:|
| Stripped executable | 1,671,160 bytes | 1,672,760 bytes |
| Median startup | 4.98 ms | 2.17 ms |
| Server peak RSS | 7.83 MiB | 6.87 MiB |
| Median ingest / recall | 0.47 / 5.85 ms | 0.88 / 9.56 ms |
| BBB LoCoMo Recall@10 without vectors | 65.79% | 65.08% and 65.78% |
| SQLite LoCoMo Recall@10 without vectors | 58.56% | 58.56% |
| BBB LongMemEval-S Recall@10 without vectors | 96.56% | 97.67% |

**Reproducibility.** The two fresh BBB LoCoMo runs differed on Recall@10 for 121 questions. [Ranking](app/retrieval.blood#L553-L568) uses observation timestamps and record IDs to break ties. The harness does not fix the clock. For LongMemEval-S, the reviewer recovered the 30 question IDs from saved results. The public cleaned dataset yielded 14,859 turns versus 14,883 originally, so the inputs differed.

**Saved results.** Rescoring the saved rankings against public evidence labels matched all 18,108 scored rows across 18 files. Recounting the saved judge verdicts also matched the answer totals. These checks reused the stored vector rankings and LLM verdicts. The review did not generate fresh embeddings or grades.

**Recovery and history.** BBB recovered 200/200 acknowledged writes after a process kill. Three additional runs verified every ID and memory text. Power loss and interrupted writes remain untested. BBB passed all 310 temporal checks, including 30 checks that repeat the same three out-of-order assertions ten times. Only BBB ran this suite.

**Build tests.** CLI, MCP stdio, HTTP, REST and C library smoke checks passed. The test suite passed 14/15 in the review environment, which blocked Unix domain socket creation.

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
