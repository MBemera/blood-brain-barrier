# Blood Brain Barrier (`bbb`) — Benchmark Report

Generated 23 Dec 2026 (AEDT) from the result files in `bench/results/`. Every number below is read directly from those JSON files. Nothing was pushed to GitHub.

**Systems compared:** BBB 0.1.0 (built with Blood 0.0.19, pre-alpha), a SQLite FTS5 BM25 baseline (with brute-force cosine + RRF in the vector track), the official `@modelcontextprotocol/server-memory` 2.2.4, Mem0 OSS 2.2.1, and LangMem 0.0.30 (LangGraph `InMemoryStore`).

**Tracks:** *no-vector* = lexical / local hashing only, no network embeddings. *vectors* = `openai/text-embedding-3-small` (1536-d) via OpenRouter, supplied to each system.

## 1. Binary & system metrics

Workload: 1,000 LoCoMo turns ingested, 200 recalls at k=10, no vectors. Cold start = median of 7 fresh starts (spawn to first ping).

| System | Install footprint (MB) | Cold start median (ms) | Peak RSS, server (MB) | Peak RSS, process tree (MB) | Ingest p50 / p95 (ms) | Recall p50 / p95 (ms) | Tokens per recall@10 | Disk after load (MB) | Crash recovery (of 200) | Temporal as_of |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| BBB (Blood Brain Barrier) | 1.67 | 4.98 | 7.8 | 32.0 | 0.472 / 0.847 | 5.85 / 8.16 | 430 | 0.72 | 200 | 280/280 in-order, 30/30 out-of-order |
| SQLite FTS5 baseline | 32.44 | 1.85 | n/a (in-process) | 32.0 | 0.388 / 0.616 | 0.56 / 0.89 | 383 | 0.32 | 200 | not supported |
| Official MCP server-memory 2.2.4 (+BM25 fallback) | 19.24 | 152.26 | 274.0 | 274.0 | 2.369 / 4.040 | 16.67 / 21.01 | 385 | 0.17 | 200 | not supported |
| Mem0 OSS 2.2.1 | 98.43 | 1206.94 | n/a (in-process) | 184.5 | 1.453 / 1.949 | 17.19 / 17.62 | 369 | 4.61 | 200 | not supported |
| LangMem 0.0.30 (LangGraph store) | 15.64 | 2.05 | n/a (in-process) | 68.2 | 0.051 / 0.087 | 3.84 / 4.10 | 311 | 0.09 | 0 | not supported |

- BBB binary: `bin/blood-brain-barrier` is 1,671,160 bytes (1.67 MB, stripped); `bin/libbbb.so` is 1,535,480 bytes.
- **Idle RSS was not measured** by `run_system.py`; only peak RSS (VmHWM) is available. Server-only peak RSS is only captured for the two server processes (BBB, official MCP server); the in-process systems (SQLite, Mem0, LangMem) only have process-tree RSS, which includes the Python interpreter.
- Footprint definitions differ by design: BBB = binary size; SQLite = Python interpreter + stdlib; official = node_modules + node binary; Mem0/LangMem = their Python package dependencies. Not like-for-like.
- Crash recovery: SIGKILL after 200 of 300 planned writes, then reopen. LangMem's store is in-memory and persists nothing unless dumped, so 0 survived. All others kept all 200.

## 2. Retrieval benchmarks

LoCoMo: all 10 conversations, 1,986 questions, 1,982 scored (4 have no evidence). LongMemEval-S: 30-question stratified slice, scored at session level. Recall@k = fraction of gold evidence units in the top k.

### LoCoMo — no-vector track

| System | Recall@5 | Recall@10 | Recall@20 | MRR | Recall p50 / p95 (ms) | Ingest p50 (ms) | Wall time (s) | Disk (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BBB (Blood Brain Barrier) | 0.5776 | **0.6579** | 0.7197 | 0.4655 | 4.29 / 8.32 | 0.35 | 11.9 | 4.20 |
| SQLite FTS5 baseline | 0.5208 | 0.5856 | 0.6550 | 0.4261 | 0.74 / 1.06 | 0.35 | 3.8 | 2.12 |
| Official MCP server-memory 2.2.4 (+BM25 fallback) | 0.5200 | 0.5875 | 0.6571 | 0.4276 | 10.53 / 14.22 | 1.64 | 33.7 | 0.92 |
| Mem0 OSS 2.2.1 | 0.4583 | 0.5008 | 0.5343 | 0.3734 | 12.38 / 13.39 | 1.42 | 34.7 | 27.27 |
| LangMem 0.0.30 (LangGraph store) | 0.2447 | 0.3125 | 0.3859 | 0.2016 | 5.27 / 6.13 | 0.05 | 10.5 | 1.23 |

### LoCoMo — vector track

The official MCP server-memory has no vector input, so it has no vector-track run.

| System | Recall@5 | Recall@10 | Recall@20 | MRR | Recall p50 / p95 (ms) | Ingest p50 (ms) | Wall time (s) | Disk (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BBB (Blood Brain Barrier) | 0.6456 | **0.7436** | 0.8198 | 0.5232 | 47.07 / 54.90 | 1.01 | 98.4 | 89.19 |
| SQLite FTS5 baseline | 0.5816 | 0.6592 | 0.7513 | 0.4835 | 189.33 / 200.26 | 0.92 | 351.7 | 97.79 |
| Mem0 OSS 2.2.1 | 0.6323 | 0.7123 | 0.7875 | 0.5292 | 238.54 / 319.17 | 216.12 | 1885.5 | 99.47 |
| LangMem 0.0.30 (LangGraph store) | 0.5970 | 0.6901 | 0.7696 | 0.4893 | 29.80 / 57.48 | 0.30 | 273.5 | 1.23 |

### LongMemEval-S (30-question slice) — no-vector track

| System | Recall@5 | Recall@10 | Recall@20 | MRR | Recall p50 / p95 (ms) | Ingest p50 (ms) | Wall time (s) | Disk (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BBB (Blood Brain Barrier) | 0.9544 | **0.9656** | 0.9656 | 0.9833 | 11.35 / 16.58 | 0.32 | 7.3 | 24.11 |
| SQLite FTS5 baseline | 0.8961 | 0.9417 | 0.9833 | 0.9524 | 1.08 / 1.89 | 0.44 | 7.8 | 29.55 |
| Official MCP server-memory 2.2.4 (+BM25 fallback) | 0.8961 | 0.9417 | 0.9500 | 0.9500 | 58.97 / 75.54 | 5.18 | 88.4 | 15.72 |
| Mem0 OSS 2.2.1 | 0.9044 | 0.9472 | 0.9472 | 0.9333 | 13.42 / 27.34 | 1.83 | 35.1 | 127.18 |
| LangMem 0.0.30 (LangGraph store) | 0.7183 | 0.8211 | 0.8711 | 0.7159 | 5.17 / 7.68 | 0.09 | 2.6 | 16.69 |

### LongMemEval-S (30-question slice) — vector track

30 questions is a small sample; differences of a few points are within noise.

| System | Recall@5 | Recall@10 | Recall@20 | MRR | Recall p50 / p95 (ms) | Ingest p50 (ms) | Wall time (s) | Disk (MB) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| BBB (Blood Brain Barrier) | 0.9656 | 0.9656 | 0.9656 | 0.9833 | 54.23 / 63.57 | 1.00 | 20.4 | 239.14 |
| SQLite FTS5 baseline | 0.9722 | 0.9722 | 0.9722 | 0.9500 | 144.62 / 169.53 | 0.98 | 23.2 | 279.81 |
| Mem0 OSS 2.2.1 | 0.9611 | 0.9722 | 0.9722 | 0.9833 | 258.50 / 554.99 | 220.87 | 3543.8 | 299.38 |
| LangMem 0.0.30 (LangGraph store) | 0.9767 | **0.9767** | 0.9767 | 0.9833 | 39.77 / 103.91 | 0.33 | 1744.1 | 16.69 |

## 3. End-to-end LLM-judged QA (60-question slice: 30 LoCoMo + 30 LongMemEval-S)

Retrieval top-40 packed into a 2,000-token budget; answerer and judge both `google/gemini-3.5-flash-lite`, temperature 0. 55 non-adversarial + 5 adversarial (4 LoCoMo category-5 + 1 LongMemEval `_abs`) questions. IDK rate = share of all 60 answers that say "I don't know" / "do not know".

### No-vector track

| System | Overall accuracy | Non-adversarial | Adversarial | IDK rate | LoCoMo (30) | LongMemEval (30) | Mean context tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| BBB (Blood Brain Barrier) | 33/60 = 0.550 | 28/55 = 0.509 | 5/5 | 24/60 = 0.400 | 0.533 | 0.567 | 1655 |
| SQLite FTS5 baseline | 30/60 = 0.500 | 25/55 = 0.455 | 5/5 | 25/60 = 0.417 | 0.467 | 0.533 | 1617 |
| Official MCP server-memory 2.2.4 (+BM25 fallback) | 32/60 = 0.533 | 27/55 = 0.491 | 5/5 | 25/60 = 0.417 | 0.500 | 0.567 | 1604 |
| Mem0 OSS 2.2.1 | 31/60 = 0.517 | 26/55 = 0.473 | 5/5 | 26/60 = 0.433 | 0.467 | 0.567 | 1549 |
| LangMem 0.0.30 (LangGraph store) | 19/60 = 0.317 | 14/55 = 0.255 | 5/5 | 37/60 = 0.617 | 0.367 | 0.267 | 1540 |

### Vector track

| System | Overall accuracy | Non-adversarial | Adversarial | IDK rate | LoCoMo (30) | LongMemEval (30) | Mean context tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| BBB (Blood Brain Barrier) | 33/60 = 0.550 | 28/55 = 0.509 | 5/5 | 24/60 = 0.400 | 0.533 | 0.567 | 1717 |
| SQLite FTS5 baseline | 35/60 = 0.583 | 30/55 = 0.545 | 5/5 | 21/60 = 0.350 | 0.533 | 0.633 | 1622 |
| Mem0 OSS 2.2.1 | 35/60 = 0.583 | 30/55 = 0.545 | 5/5 | 22/60 = 0.367 | 0.533 | 0.633 | 1715 |
| LangMem 0.0.30 (LangGraph store) | 35/60 = 0.583 | 30/55 = 0.545 | 5/5 | 27/60 = 0.450 | 0.567 | 0.600 | 1727 |

The official MCP server-memory has no vector track.

## 4. Caveats & fairness notes

- **Official MCP server-memory native search returns nothing for these questions.** `official_native_search_probe.json`: native `search_nodes` returned 0 non-empty results for all 1,986 LoCoMo questions and all 30 LongMemEval questions (it does whole-query substring matching). Every official number above therefore comes from the harness's documented fallback: open the scope entity and rank its observations with BM25. That makes the official row a BM25-assisted version, not the server's out-of-the-box behaviour (which would score ~0).
- **Blood 0.0.19 is pre-alpha.** BBB was built and tested on it (`blood check`, 15/15 `blood test`, lint, smoke tests all pass per `BUILD_NOTES.md`), but the language and runtime are pre-alpha, so expect breaking changes.
- **Mem0 spaCy warning.** Every Mem0 run printed `Failed to load spaCy lemma model / full model: spaCy is not installed`. Mem0's lemmatisation for keyword/BM25 features is therefore disabled. Mem0 was also run with `infer=False` (raw turns stored, no LLM fact extraction), so no LLM extraction cost or behaviour is included.
- **No-vector Mem0/LangMem use a local 256-d hashing bag-of-words embedder**, not real embeddings, because both are vector stores underneath.
- **BBB did not gain from vectors on QA.** BBB retrieval improved clearly with vectors (LoCoMo R@10 0.658 → 0.744), but its QA accuracy was identical on both tracks (33/60). The retrieved context did change (0 of 60 questions had identical packed context; mean Jaccard overlap 0.57), yet the same number were judged correct. On QA, BBB (0.550) trails SQLite, Mem0 and LangMem with vectors (all 0.583, 35/60).
- **QA slice is small (60 questions).** One question = 1.7 points. All systems scored 5/5 on the adversarial questions, so all differences come from the 55 non-adversarial ones. Treat QA gaps of 1–3 questions as ties.
- **An earlier pilot (`qa_bbb_novec_pilot_badjudge.json`) is excluded.** Its judge returned truncated verdicts (`COR`) and scored 0/60; it was discarded and the run repeated.
- **Latency and wall time are not isolated.** Several runs overlapped on the same machine, and the vector-track wall times include embedding lookups. Mem0 in the vector track calls the embedding API itself per item (ingest p50 ~216–221 ms), while BBB, SQLite and LangMem used the shared embedding cache, so Mem0's vector-track timings and its cache-miss API cost are not comparable like-for-like. LangMem vector LongMemEval ingest shows p50 0.33 ms but p95 333 ms (batch embedding on cache misses).
- **Disk bytes** are the sum over per-conversation stores. BBB and SQLite store the 1536-d vectors, so their vector-track disk grows a lot (BBB LoCoMo 4.2 → 89.2 MB). LangMem reports the same disk on both tracks (LoCoMo 1.23 MB, LongMemEval 16.69 MB), so its figure appears not to include vector storage; do not compare it with the others on the vector track.
- **LongMemEval MRR for BBB is 0.9833** in the result file, while `BUILD_NOTES.md` lists 0.9667 for the earlier post-fix run; the table uses the result file.
- Only BBB implements temporal validity / `as_of` / superseding; the others have no such API in the interface used here, so that feature is not part of the retrieval or QA comparison.

## 5. OpenRouter spend

Checked via `GET https://openrouter.ai/api/v1/key` after all runs finished: **usage $0.88620711**, key limit $5.00, **remaining $4.11379289**. This is the lifetime usage of this key, which includes the discarded pilot and the embedding calls, not only the final QA runs.
