"""LLM-judged end-to-end QA on the stratified slices (30 LoCoMo + 30 LongMemEval-S questions).

Same answering model and judge (google/gemini-3.5-flash-lite) for every system.
Usage: python run_qa.py --system bbb [--vectors] [--budget 2000]
"""
import argparse, json, os, sys, time, tempfile, shutil, re
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import datasets, adapters, or_chat

BENCH = os.path.dirname(os.path.abspath(__file__))
RES = os.path.join(BENCH, "results")

ANSWER_SYS = ("You answer questions about a long conversation history using only the memory snippets provided. "
              "Each snippet may start with a date or speaker. Answer briefly (a few words or one sentence). "
              "If the snippets do not contain the information, reply exactly: I don't know.")

JUDGE_SYS = "You grade answers to questions. Reply with exactly one word: CORRECT or WRONG."

def judge_prompt(q, gold, ans, adversarial):
    extra = ""
    if adversarial:
        extra = ("\nThis is an adversarial/unanswerable question: the gold behaviour is to say the information is not available "
                 "(e.g. 'I don't know', 'not mentioned'). Mark CORRECT only if the model answer declines or says it is unknown/not mentioned; "
                 "if it gives a specific factual answer, mark WRONG.")
    return (f"Question: {q}\nGold answer: {gold}\nModel answer: {ans}\n{extra}\n\n"
            "Mark CORRECT if the model answer is semantically equivalent to the gold answer (paraphrases, different date formats, "
            "extra detail that does not contradict the gold answer are fine). Otherwise mark WRONG. Reply CORRECT or WRONG.")

def pack(hits, budget_tokens):
    out, used = [], 0
    for h in hits:
        t = max(1, len(h["text"]) // 4)
        if out and used + t > budget_tokens:
            break
        out.append(h); used += t
    return out, used

def build_jobs(system, vectors, budget, k=40):
    jobs = []
    embed_many = None
    if vectors:
        from embed_cache import embed_many
    lq = datasets.locomo_slice_qids()
    groups = [("locomo", c, [q for q in c["questions"] if q["qid"] in lq]) for c in datasets.locomo()]
    groups += [("lme", c, c["questions"]) for c in datasets.longmemeval(slice_only=True)]
    for ds, conv, qs in groups:
        if not qs:
            continue
        wd = tempfile.mkdtemp(prefix=f"bbb-qa-{system}-")
        s = adapters.SYSTEMS[system](wd, vectors)
        s.start()
        items = [dict(it) for it in conv["items"]]
        if vectors:
            for it, v in zip(items, embed_many([it["text"] for it in items])):
                it["vector"] = v
        s.add(conv["id"], items)
        for q in qs:
            qvec = embed_many([q["question"]])[0] if vectors else None
            t = time.perf_counter()
            hits = s.search(conv["id"], q["question"], k, qvec)
            lat = (time.perf_counter() - t) * 1000
            packed, used = pack(hits, budget)
            jobs.append({"dataset": ds, "qid": q["qid"], "question": q["question"], "gold": q["answer"], "category": q["category"],
                         "adversarial": bool(q["adversarial"]), "question_date": q.get("question_date"),
                         "context": [h["text"] for h in packed], "context_tokens_est": used, "n_hits": len(packed), "recall_ms": lat})
        s.close()
        shutil.rmtree(wd, ignore_errors=True)
    return jobs

def answer_and_judge(job):
    ctx = "\n".join(f"- {t}" for t in job["context"]) or "(no memories returned)"
    qd = f" (question date: {job['question_date']})" if job.get("question_date") else ""
    user = f"Memory snippets:\n{ctx}\n\nQuestion{qd}: {job['question']}\nAnswer:"
    ans = or_chat.chat([{"role": "system", "content": ANSWER_SYS}, {"role": "user", "content": user}], max_tokens=120).strip()
    verdict = or_chat.chat([{"role": "system", "content": JUDGE_SYS}, {"role": "user", "content": judge_prompt(job["question"], job["gold"], ans, job["adversarial"])}], max_tokens=400).strip().upper()
    job = dict(job)
    job["answer"] = ans
    job["judge_raw"] = verdict
    job["correct"] = verdict.startswith("CORRECT")
    return job

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--system", required=True)
    ap.add_argument("--vectors", action="store_true")
    ap.add_argument("--budget", type=int, default=2000)
    a = ap.parse_args()
    track = "vectors" if a.vectors else "novec"
    u0 = or_chat.key_usage()
    jobs = build_jobs(a.system, a.vectors, a.budget)
    with ThreadPoolExecutor(6) as ex:
        rows = list(ex.map(answer_and_judge, jobs))
    u1 = or_chat.key_usage()
    def acc(rs):
        return sum(r["correct"] for r in rs) / len(rs) if rs else None
    summary = {"system": a.system, "track": track, "budget_tokens": a.budget, "questions": len(rows), "accuracy": acc(rows),
               "answer_model": or_chat.MODEL, "judge_model": or_chat.MODEL,
               "mean_context_tokens_est": sum(r["context_tokens_est"] for r in rows) / len(rows),
               "mean_hits": sum(r["n_hits"] for r in rows) / len(rows),
               "chat_stats": dict(or_chat.STATS), "key_usage_before": u0, "key_usage_after": u1,
               "by_dataset": {}}
    for ds in ["locomo", "lme"]:
        rs = [r for r in rows if r["dataset"] == ds]
        cats = {}
        for r in rs:
            cats.setdefault(str(r["category"]), []).append(r)
        summary["by_dataset"][ds] = {"n": len(rs), "accuracy": acc(rs), "by_category": {c: {"n": len(v), "accuracy": acc(v)} for c, v in sorted(cats.items())}}
    os.makedirs(RES, exist_ok=True)
    json.dump({"summary": summary, "rows": rows}, open(os.path.join(RES, f"qa_{a.system}_{track}.json"), "w"), indent=1)
    print(json.dumps(summary))

if __name__ == "__main__":
    main()
