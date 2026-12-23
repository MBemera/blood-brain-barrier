import sys, json, tempfile, subprocess, os
sys.path.insert(0,'.')
import adapters, run_system
wd=tempfile.mkdtemp(prefix="bbb-crashdbg-")
cfg=tempfile.mktemp(suffix=".json"); json.dump({"system":"bbb","wd":wd,"kill_after":200,"n":300}, open(cfg,"w"))
p=subprocess.run([sys.executable,"run_system.py","--crash-child",cfg],capture_output=True,text=True)
print(p.returncode, p.stdout, p.stderr[-500:])
d=os.path.join(wd,"bbb-data"); print(os.listdir(d))
r=subprocess.run([os.path.join(adapters.ROOT,'bin/bbb'),'--data',d,'export'],capture_output=True,text=True)
print('rc',r.returncode, r.stdout[:100], r.stderr[:500])
