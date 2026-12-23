"""System metrics: cold start, ingest/recall latency, peak RSS, footprint, disk, crash recovery,
temporal as_of / contradiction accuracy, tokens per recall.

Usage: python run_system.py --system bbb   (use bench/.venv-comp/bin/python for mem0/langmem)
Writes results/system_<system>.json
"""
import argparse, json, os, sys, time, tempfile, shutil, subprocess, statistics, random, signal
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import datasets, adapters

BENCH = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(BENCH, "results")

def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs)-1, int(round(p/100*(len(xs)-1))))] if xs else None

def proc_hwm_kb(pid):
    try:
        for l in open(f"/proc/{pid}/status"):
            if l.startswith("VmHWM:"):
                return int(l.split()[1])
    except OSError:
        return None

def workload_items(n):
    L = datasets.locomo()
    items = [it for c in L for it in c["items"]]
    qs = [q["question"] for c in L for q in c["questions"]]
    return items[:n], qs

def child_run(system, mode, out):
    """Runs inside a fresh process so ru_maxrss belongs to this system only."""
    wd = tempfile.mkdtemp(prefix=f"bbb-sys-{system}-")
    items, qs = workload_items(1000)
    res = {}
    t0 = time.perf_counter()
    s = adapters.SYSTEMS[system](wd)
    s.start()
    s.ping()
    res["cold_start_ms"] = (time.perf_counter() - t0) * 1000
    if mode == "cold":
        s.close()
        json.dump(res, open(out, "w")); shutil.rmtree(wd, ignore_errors=True); return
    ing = []
    for it in items:
        t = time.perf_counter(); s.add("w", [dict(it)]); ing.append((time.perf_counter() - t) * 1000)
    rec = []
    toks = []
    random.seed(1)
    for i in range(200):
        q = qs[i % len(qs)]
        t = time.perf_counter(); hits = s.search("w", q, 10); rec.append((time.perf_counter() - t) * 1000)
        toks.append(sum(max(1, len(h["text"]) // 4) for h in hits))
    res.update({
        "ingest_ms": {"n": len(ing), "p50": pct(ing, 50), "p95": pct(ing, 95), "p99": pct(ing, 99), "mean": statistics.mean(ing)},
        "recall_ms": {"n": len(rec), "p50": pct(rec, 50), "p95": pct(rec, 95), "p99": pct(rec, 99), "mean": statistics.mean(rec)},
        "tokens_per_recall_at10": statistics.mean(toks),
    })
    rss = s.rss_kb() if hasattr(s, "rss_kb") else None
    s.close()
    res["disk_bytes_after_load"] = s.disk_bytes()
    res["server_peak_rss_kb"] = rss
    json.dump(res, open(out, "w"))
    shutil.rmtree(wd, ignore_errors=True)

def spawn(system, mode):
    out = tempfile.mktemp(suffix=".json")
    pid = os.fork()
    if pid == 0:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 2)
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__), "--child", system, mode, out])
    _, status, ru = os.wait4(pid, 0)
    if not os.path.exists(out):
        return {"error": f"child status {status}"}
    r = json.load(open(out)); os.remove(out)
    r["process_tree_peak_rss_kb"] = ru.ru_maxrss
    return r

def crash_test(system, n=300, kill_after=200):
    """Ingest n items; SIGKILL after kill_after (server systems) and reopen; count surviving items."""
    wd = tempfile.mkdtemp(prefix=f"bbb-crash-{system}-")
    items, qs = workload_items(n)
    spec = {"system": system, "wd": wd, "kill_after": kill_after, "n": n}
    cfg = tempfile.mktemp(suffix=".json"); json.dump(spec, open(cfg, "w"))
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--crash-child", cfg], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    out, err = p.communicate(timeout=600)
    # reopen in this process and count
    s = adapters.SYSTEMS[system](wd)
    try:
        s.start()
        if system == "bbb":
            r = s.rpc.call("memory.export", {})
            if "error" in r:
                raise RuntimeError(str(r["error"]))
            survived = len(r["result"]["records"])
        else:
            seen = set()
            for q in qs[:80]:
                for h in s.search("w", q, 50):
                    seen.add(h["id"])
            if system == "official":
                t, _ = s.rpc.tool("read_graph", {})
                survived = t.count("[D")
            else:
                survived = len(seen)
        s.close()
    except Exception as e:
        survived = f"reopen failed: {e!r}"
    shutil.rmtree(wd, ignore_errors=True)
    return {"killed_after": kill_after, "total_planned": n, "survived": survived, "child_exit": p.returncode, "child_log": out.strip()[-300:]}

def crash_child(cfg):
    spec = json.load(open(cfg))
    items, qs = workload_items(spec["n"])
    s = adapters.SYSTEMS[spec["system"]](spec["wd"])
    s.start()
    for i, it in enumerate(items):
        s.add("w", [dict(it)])
        if i + 1 == spec["kill_after"]:
            print(f"killing after {i+1}", flush=True)
            if not s.in_process:
                s.kill()          # SIGKILL the server
                os.kill(os.getpid(), signal.SIGKILL)
            else:
                os.kill(os.getpid(), signal.SIGKILL)  # hard kill, no cleanup
    s.close()

def temporal_suite(system):
    """Temporal as_of and contradiction checks. Only BBB implements validity intervals natively;
    for other systems we record whether the API exposes temporal validity at all."""
    if system != "bbb":
        return {"supported": False, "note": "no temporal validity / as_of / supersede API exposed by this system's interface used here"}
    B = os.path.join(adapters.ROOT, "bin/bbb")
    DAY = 86_400_000
    T0 = 1_700_000_000_000
    cases = []
    def rpc(D, m, p, i=[0]):
        i[0] += 1
        o = subprocess.run([B, "--data", D, "rpc", json.dumps({"jsonrpc": "2.0", "id": i[0], "method": m, "params": p})], capture_output=True, text=True).stdout
        return json.loads(o).get("result")
    subjects = ["Caroline", "Melanie", "John", "Priya", "Wei", "Omar", "Sofia", "Liam"]
    preds = ["lives_in", "works_at", "drives", "uses_phone"]
    cities = ["Melbourne", "Geelong", "Ballarat", "Bendigo", "Warrnambool", "Shepparton"]
    rnd = random.Random(7)
    passed = 0; total = 0
    for k in range(40):
        D = tempfile.mkdtemp()
        subj = rnd.choice(subjects); pred = rnd.choice(preds)
        vals = rnd.sample(cities, 3)
        t_changes = sorted(rnd.sample(range(1, 60), 2))
        rpc(D, "memory.remember", {"tier": "semantic", "subject": subj, "predicate": pred, "object": vals[0], "content": f"{subj} {pred} {vals[0]}", "valid_from": T0})
        rpc(D, "memory.remember", {"tier": "semantic", "subject": subj, "predicate": pred, "object": vals[1], "content": f"{subj} {pred} {vals[1]}", "valid_from": T0 + t_changes[0]*DAY})
        rpc(D, "memory.remember", {"tier": "semantic", "subject": subj, "predicate": pred, "object": vals[2], "content": f"{subj} {pred} {vals[2]}", "valid_from": T0 + t_changes[1]*DAY})
        probes = [(0, vals[0]), (t_changes[0]-1 if t_changes[0] > 0 else 0, vals[0]), (t_changes[0], vals[1]), (t_changes[1]-1, vals[1]), (t_changes[1], vals[2]), (t_changes[1]+30, vals[2])]
        for day, expect in probes:
            r = rpc(D, "memory.recall", {"query": f"{subj} {pred}", "as_of": T0 + day*DAY + 1000, "limit": 10})
            objs = [h["record"]["object"] for h in r["hits"] if h["record"]["subject"] == subj and h["record"]["predicate"] == pred]
            total += 1
            ok = objs == [expect]
            passed += ok
            if not ok and len(cases) < 8:
                cases.append({"k": k, "day": day, "expect": expect, "got": objs})
        # current (no as_of) must return only latest
        r = rpc(D, "memory.recall", {"query": f"{subj} {pred}", "limit": 10})
        objs = [h["record"]["object"] for h in r["hits"] if h["record"]["subject"] == subj and h["record"]["predicate"] == pred]
        total += 1; ok = objs == [vals[2]]; passed += ok
        if not ok and len(cases) < 8:
            cases.append({"k": k, "day": "now", "expect": vals[2], "got": objs})
        shutil.rmtree(D, ignore_errors=True)
    # out-of-order arrival: newest written first, older fact arrives later
    ooo_pass = 0; ooo_total = 0
    for k in range(10):
        D = tempfile.mkdtemp()
        rpc(D, "memory.remember", {"tier": "semantic", "subject": "Caroline", "predicate": "lives_in", "object": "Geelong", "content": "Caroline lives_in Geelong", "valid_from": T0 + 10*DAY})
        rpc(D, "memory.remember", {"tier": "semantic", "subject": "Caroline", "predicate": "lives_in", "object": "Melbourne", "content": "Caroline lives_in Melbourne", "valid_from": T0})
        for day, expect in [(5, "Melbourne"), (11, "Geelong")]:
            r = rpc(D, "memory.recall", {"query": "Caroline lives_in", "as_of": T0 + day*DAY, "limit": 10})
            objs = [h["record"]["object"] for h in r["hits"] if h["record"]["subject"] == "Caroline"]
            ooo_total += 1; ooo_pass += objs == [expect]
        r = rpc(D, "memory.recall", {"query": "Caroline lives_in", "limit": 10})
        objs = [h["record"]["object"] for h in r["hits"] if h["record"]["subject"] == "Caroline"]
        ooo_total += 1; ooo_pass += objs == ["Geelong"]
        shutil.rmtree(D, ignore_errors=True)
    return {"supported": True, "in_order": {"passed": passed, "total": total, "accuracy": passed/total}, "out_of_order": {"passed": ooo_pass, "total": ooo_total, "accuracy": ooo_pass/ooo_total}, "failures_sample": cases}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--system")
    ap.add_argument("--child", nargs=3)
    ap.add_argument("--crash-child")
    a = ap.parse_args()
    if a.child:
        child_run(a.child[0], a.child[1], a.child[2]); return
    if a.crash_child:
        crash_child(a.crash_child); return
    os.makedirs(RES, exist_ok=True)
    sysname = a.system
    cold = [spawn(sysname, "cold").get("cold_start_ms") for _ in range(7)]
    full = spawn(sysname, "full")
    out = {"system": sysname, "cold_start_ms_runs": cold, "cold_start_ms_median": statistics.median([c for c in cold if c is not None]) if any(c is not None for c in cold) else None, **full}
    s = adapters.SYSTEMS[sysname](tempfile.mkdtemp())
    out["footprint_bytes"] = s.footprint_bytes()
    out["crash_recovery"] = crash_test(sysname)
    out["temporal"] = temporal_suite(sysname)
    json.dump(out, open(os.path.join(RES, f"system_{sysname}.json"), "w"), indent=1)
    print(json.dumps(out, indent=1))

if __name__ == "__main__":
    main()
