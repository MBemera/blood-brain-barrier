p='run_system.py'; s=open(p).read()
old=s[s.index('def spawn(system, mode):'):s.index('def crash_test')]
new='''def spawn(system, mode):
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

'''
s=s.replace(old,new)
open(p,'w').write(s)
