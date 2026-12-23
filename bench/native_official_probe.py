"""Count how often official server-memory native search_nodes returns anything for benchmark questions."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import datasets, adapters
out = {}
for ds in ["locomo", "lme"]:
    convs = datasets.locomo() if ds == "locomo" else datasets.longmemeval(slice_only=True)
    nq = nonempty = nobs = 0
    for conv in convs:
        wd = tempfile.mkdtemp(prefix="bbb-native-")
        s = adapters.OfficialMemory(wd); s.start()
        s.add(conv["id"], conv["items"])
        for q in conv["questions"]:
            txt, _ = s.rpc.tool("search_nodes", {"query": q["question"]})
            res = s._parse(txt, conv["id"])
            nq += 1; nonempty += bool(res); nobs += len(res)
        s.close()
    out[ds] = {"questions": nq, "native_nonempty": nonempty, "native_observations_returned": nobs}
print(json.dumps(out))
json.dump(out, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "results", "official_native_search_probe.json"), "w"), indent=1)
