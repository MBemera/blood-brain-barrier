import json, subprocess, sys, tempfile, os
cmd = sys.argv[1:]
msgs = [
 {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"t","version":"1"}}},
 {"jsonrpc":"2.0","method":"notifications/initialized"},
 {"jsonrpc":"2.0","id":2,"method":"tools/list","params":{"_meta":{"io.modelcontextprotocol/protocolVersion":"2026-07-28"}}},
 {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"bbb_observe","arguments":{"content":"Caroline lives in Melbourne"}}},
 {"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"create_entities","arguments":{"entities":[{"name":"Melanie","entityType":"person","observations":["Melanie paints sunrises"]}]}}},
 {"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"search_nodes","arguments":{"query":"Melanie"}}},
 {"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"bbb_recall","arguments":{"query":"Where does Caroline live?"}}},
 {"jsonrpc":"2.0","id":7,"method":"server/discover","params":{}},
]
p = subprocess.run(cmd, input="".join(json.dumps(m)+"\n" for m in msgs), capture_output=True, text=True, timeout=60)
for line in p.stdout.splitlines():
    print(line[:700])
print("STDERR:", p.stderr[:500])
