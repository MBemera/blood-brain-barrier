"""Retrieval benchmark: LoCoMo (all 10 conversations) and LongMemEval-S (30-question stratified slice).

Usage: python run_retrieval.py --system bbb [--vectors] [--lme-full]
Writes results/<system>_<track>_<dataset>.json
"""
import argparse, json, os, sys, time, tempfile, shutil, resource, statistics
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import datasets, adapters

BENCH = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(BENCH, "results")
KS = [5, 10, 20]

def rss_peak_kb():
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss

def evidence_units(dataset, hits, q):
    if dataset == "locomo":
        return [h["id"] for h in hits]
    # LongMemEval: map turns to sessions, keep ranked unique sessions
    out = []
    for h in hits:
        sid = h["id"].rsplit("#", 1)[0]
        if sid not in out:
            out.append(sid)
    return out

def score(dataset, hits, q, k):
    ev = set(q["evidence"])
    if not ev:
        return None, None
    units = evidence_units(dataset, hits, q)
    top = units[:k]
    rec = len(ev & set(top)) / len(ev)
    rr = 0.0
    for i, u in enumerate(units):
        if u in ev:
            rr = 1.0 / (i + 1)
            break
    return rec, rr

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", required=True)
    ap.add_argument("--vectors", action="store_true")
    ap.add_argument("--dataset", choices=["locomo", "lme"], required=True)
    ap.add_argument("--lme-full", action="store_true")
    ap.add_argument("--maxk", type=int, default=20)
    a = ap.parse_args()
    os.makedirs(RES, exist_ok=True)
    track = "vectors" if a.vectors else "novec"
    if a.dataset == "locomo":
        convs = datasets.locomo()
    else:
        convs = datasets.longmemeval(slice_only=not a.lme_full)
    embed_many = None
    if a.vectors:
        from embed_cache import embed_many
    rows = []
    ingest_lat = []
    recall_lat = []
    t_start = time.perf_counter()
    disk = 0
    for conv in convs:
        wd = tempfile.mkdtemp(prefix=f"bbb-ret-{a.system}-")
        s = adapters.SYSTEMS[a.system](wd, a.vectors)
        s.start()
        items = [dict(it) for it in conv["items"]]
        if a.vectors:
            vecs = embed_many([it["text"] for it in items])
            for it, v in zip(items, vecs):
                it["vector"] = v
        # ingest one at a time to record per-item latency
        for it in items:
            t = time.perf_counter()
            s.add(conv["id"], [it])
            ingest_lat.append((time.perf_counter() - t) * 1000)
        for q in conv["questions"]:
            qvec = embed_many([q["question"]])[0] if a.vectors else None
            t = time.perf_counter()
            hits = s.search(conv["id"], q["question"], a.maxk, qvec)
            recall_lat.append((time.perf_counter() - t) * 1000)
            row = {"qid": q["qid"], "category": q["category"], "abstention": q["adversarial"], "n_evidence": len(q["evidence"]),
                   "hits": [h["id"] for h in hits], "hit_texts": [h["text"] for h in hits]}
            for k in KS:
                rec, rr = score(a.dataset, hits, q, k)
                row[f"recall@{k}"] = rec
            _, rr = score(a.dataset, hits, q, a.maxk)
            row["rr"] = rr
            rows.append(row)
        s.close()
        disk += s.disk_bytes()
        shutil.rmtree(wd, ignore_errors=True)
    def pct(xs, p):
        xs = sorted(xs)
        return xs[min(len(xs)-1, int(round(p/100*(len(xs)-1))))] if xs else None
    scored = [r for r in rows if r["recall@10"] is not None]
    summary = {"system": a.system, "track": track, "dataset": a.dataset, "questions": len(rows), "scored_questions": len(scored),
               "wall_s": round(time.perf_counter() - t_start, 1), "disk_bytes_total": disk,
               "ingest_ms": {"n": len(ingest_lat), "p50": pct(ingest_lat, 50), "p95": pct(ingest_lat, 95), "p99": pct(ingest_lat, 99)},
               "recall_ms": {"n": len(recall_lat), "p50": pct(recall_lat, 50), "p95": pct(recall_lat, 95), "p99": pct(recall_lat, 99)},
               "peak_rss_kb_harness_proc": rss_peak_kb()}
    for k in KS:
        summary[f"recall@{k}"] = sum(r[f"recall@{k}"] for r in scored) / len(scored) if scored else None
    summary["mrr"] = sum(r["rr"] for r in scored) / len(scored) if scored else None
    cats = {}
    for r in scored:
        cats.setdefault(str(r["category"]), []).append(r)
    summary["by_category"] = {c: {"n": len(v), "recall@10": sum(x["recall@10"] for x in v)/len(v), "mrr": sum(x["rr"] for x in v)/len(v)} for c, v in sorted(cats.items())}
    name = f"{a.system}_{track}_{a.dataset}{'_full' if a.lme_full else ''}"
    json.dump({"summary": summary, "rows": rows}, open(os.path.join(RES, name + ".json"), "w"))
    print(json.dumps(summary))

if __name__ == "__main__":
    main()
