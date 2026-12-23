p='run_system.py'; s=open(p).read()
old='''            txt = subprocess.run([os.path.join(adapters.ROOT, "bin/bbb"), "--data", s.dir, "export"], capture_output=True, text=True).stdout
            survived = len(json.loads(txt)["records"])'''
new='''            r = s.rpc.call("memory.export", {})
            if "error" in r:
                raise RuntimeError(str(r["error"]))
            survived = len(r["result"]["records"])'''
assert old in s
s=s.replace(old,new)
open(p,'w').write(s)
