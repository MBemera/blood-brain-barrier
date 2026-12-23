import json, subprocess, tempfile
D = tempfile.mkdtemp()
B = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bin", "bbb")
n=[0]
def rpc(m, p):
    n[0]+=1
    out = subprocess.run([B,"--data",D,"rpc",json.dumps({"jsonrpc":"2.0","id":n[0],"method":m,"params":p})],capture_output=True,text=True).stdout
    return json.loads(out)
T0=1_700_000_000_000
print(rpc("memory.remember", {"tier":"semantic","subject":"Caroline","predicate":"lives_in","object":"Melbourne","content":"Caroline lives in Melbourne","valid_from":T0}))
print(rpc("memory.remember", {"tier":"semantic","subject":"Caroline","predicate":"lives_in","object":"Geelong","content":"Caroline lives in Geelong","valid_from":T0+10*86400_000}))
for label, q in [("now", {"query":"Where does Caroline live"}),
                 ("as_of before move", {"query":"Where does Caroline live","as_of":T0+5*86400_000}),
                 ("include_superseded", {"query":"Where does Caroline live","include_superseded":True})]:
    r = rpc("memory.recall", q)
    print(label, [(h["record"]["object"], h["record"]["valid_from"], h["record"]["valid_to"]) for h in r.get("result",{}).get("hits",[])], r.get("error"))
print(json.dumps(rpc("memory.history", {"subject":"Caroline"}))[:1500])
for d in [11, 30, 200]:
    r = rpc("memory.recall", {"query":"Where does Caroline live","as_of":T0+d*86400_000})
    print("as_of T0+%dd"%d, [(h["record"]["object"]) for h in r.get("result",{}).get("hits",[])])
