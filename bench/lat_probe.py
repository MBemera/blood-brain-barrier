import json, subprocess, sys, tempfile, time, os
D = tempfile.mkdtemp()
p = subprocess.Popen([os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "bbb"), "--data", D, "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
n = 0
def call(method, params):
    global n
    n += 1
    t = time.perf_counter()
    p.stdin.write(json.dumps({"jsonrpc":"2.0","id":n,"method":method,"params":params})+"\n"); p.stdin.flush()
    line = p.stdout.readline()
    return (time.perf_counter()-t)*1000, line
texts = ["Caroline went to the LGBTQ support group on 7 May 2023", "Melanie painted a sunrise for her friend", "John adopted a dog named Buddy from the shelter", "The weather in Geelong was rainy on Tuesday"]
for k in range(int(sys.argv[1])):
    for size in [100]:
        pass
    dt, line = call("tools/call", {"name":"bbb_observe","arguments":{"content": f"{texts[k%4]} item {k}", "scope":{"session":"s1"}}})
    if k in (0, 9, 99, 499, 999, 1999):
        r = call("tools/call", {"name":"bbb_recall","arguments":{"query":"dog named Buddy shelter","limit":5}})
        print(k+1, "ingest ms", round(dt,2), "recall ms", round(r[0],2))
p.stdin.close(); p.wait()
