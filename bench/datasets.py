"""Dataset loading and slice selection for the BBB benchmark."""
import json, os, re, datetime

BENCH = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BENCH, "data")

def _ms(dt):
    return int(dt.replace(tzinfo=datetime.timezone.utc).timestamp() * 1000)

def parse_locomo_dt(s):
    try:
        return _ms(datetime.datetime.strptime(s.strip(), "%I:%M %p on %d %B, %Y"))
    except Exception:
        return None

def parse_lme_dt(s):
    try:
        return _ms(datetime.datetime.strptime(s.strip(), "%Y/%m/%d (%a) %H:%M"))
    except Exception:
        return None

def locomo():
    """Returns list of conversations: {id, items:[...], questions:[...]}."""
    d = json.load(open(os.path.join(DATA, "locomo10.json")))
    out = []
    for s in d:
        c = s["conversation"]
        items = []
        idx = 1
        while f"session_{idx}" in c:
            ts = parse_locomo_dt(c.get(f"session_{idx}_date_time", "") or "")
            for t in c[f"session_{idx}"]:
                text = f"{t['speaker']}: {t['text']}"
                if t.get("blip_caption"):
                    text += f" [shared image: {t['blip_caption']}]"
                items.append({"id": t["dia_id"], "text": text, "ts_ms": ts, "session": f"session_{idx}", "date": c.get(f"session_{idx}_date_time", "")})
            idx += 1
        qs = []
        for i, q in enumerate(s["qa"]):
            qs.append({"qid": f"{s['sample_id']}#{i}", "question": q["question"], "answer": str(q.get("answer", q.get("adversarial_answer", ""))),
                       "category": q["category"], "evidence": q.get("evidence", []) or [], "adversarial": q["category"] == 5})
        out.append({"id": s["sample_id"], "items": items, "questions": qs})
    return out

def longmemeval(slice_only=False):
    d = json.load(open(os.path.join(DATA, "longmemeval_s.json")))
    if slice_only:
        ids = set(json.load(open(os.path.join(DATA, "lme_slice_ids.json"))))
        d = [x for x in d if x["question_id"] in ids]
    out = []
    for x in d:
        items = []
        for s, sid, dt in zip(x["haystack_sessions"], x["haystack_session_ids"], x["haystack_dates"]):
            ts = parse_lme_dt(dt)
            for j, t in enumerate(s):
                items.append({"id": f"{sid}#{j}", "text": f"[{dt}] {t['role']}: {t['content']}", "ts_ms": ts, "session": sid, "date": dt})
        out.append({"id": x["question_id"], "items": items, "questions": [{
            "qid": x["question_id"], "question": x["question"], "answer": str(x["answer"]), "category": x["question_type"],
            "evidence": x.get("answer_session_ids", []) or [], "question_date": x["question_date"],
            "adversarial": x["question_id"].endswith("_abs")}]})
    return out

def locomo_slice_qids():
    return {f"{sid}#{i}" for sid, i in json.load(open(os.path.join(DATA, "locomo_slice_ids.json")))}
