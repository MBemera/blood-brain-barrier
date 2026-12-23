#!/usr/bin/env bash
set -euo pipefail

BIN="${1:-./bin/bbb}"
if [ ! -x "$BIN" ]; then
    echo "ERROR: $BIN not found or not executable; run ./build.sh first" >&2
    exit 1
fi

TMPDIR="$(mktemp -d -t bbb-smoke-XXXXXX)"
trap 'rm -rf "$TMPDIR"' EXIT

echo "[smoke] 1. Version check"
VER="$("$BIN" --version)"
echo "  version: $VER"
echo "$VER" | grep -q "blood-brain-barrier"

echo "[smoke] 2. CLI observe / remember / recall / history / consolidate / stats"
OBS1="$("$BIN" --data "$TMPDIR" observe "Agent ran smoke test" --agent a1 --project demo)"
echo "$OBS1" | grep -q '"tier":"episodic"'

REM1="$("$BIN" --data "$TMPDIR" remember "Blood compiles to native code" --subject Blood --predicate compiles_to --object "native code" --project demo)"
ID1="$(printf '%s' "$REM1" | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')"

REM2="$("$BIN" --data "$TMPDIR" remember "Blood compiles to native code and cdylib" --subject Blood --predicate compiles_to --object "native code and cdylib" --project demo)"
echo "$REM2" | grep -q "$ID1"

REC="$("$BIN" --data "$TMPDIR" recall "Blood native cdylib" --limit 5 --budget 100)"
echo "$REC" | grep -q "native code and cdylib"

HIST="$("$BIN" --data "$TMPDIR" history Blood --project demo)"
HIST_COUNT="$(printf '%s' "$HIST" | python3 -c 'import sys,json; print(json.load(sys.stdin)["count"])')"
[ "$HIST_COUNT" -ge 2 ]

STATS="$("$BIN" --data "$TMPDIR" stats)"
echo "$STATS" | grep -q '"merkle_root"'

echo "[smoke] 3. MCP stdio (legacy initialize + stateless _meta + server-memory shim)"
MCP_OUT="$(printf '%s\n%s\n%s\n%s\n%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"smoke","version":"1"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{"_meta":{"protocolVersion":"2025-06-18"}}}' \
  '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"_meta":{"client":"smoke"},"name":"create_entities","arguments":{"entities":[{"name":"SmokeNode","entityType":"Test","observations":["passed stdio"]}]}}}' \
  '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"read_graph","arguments":{}}}' \
  | "$BIN" --data "$TMPDIR" mcp)"

# Verify exactly 4 JSON-RPC response lines (notification produces no output -> clean stdout)
LINE_COUNT="$(printf '%s\n' "$MCP_OUT" | wc -l)"
[ "$LINE_COUNT" -eq 4 ]
echo "$MCP_OUT" | grep -q '"protocolVersion":"2025-06-18"'
echo "$MCP_OUT" | grep -q 'SmokeNode'
echo "$MCP_OUT" | grep -q 'passed stdio'

echo "[smoke] 4. Streamable HTTP MCP + REST"
PORT="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
"$BIN" --data "$TMPDIR" serve --http "127.0.0.1:${PORT}" >/dev/null 2>&1 &
SRV_PID=$!
trap 'kill "$SRV_PID" 2>/dev/null || true; rm -rf "$TMPDIR"' EXIT

# Wait up to 3s for HTTP server to listen
for _ in $(seq 1 30); do
    if python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${PORT}/health', timeout=0.5)" >/dev/null 2>&1; then
        break
    fi
    sleep 0.1
done

HTTP_RES="$(python3 - "$PORT" <<'PY'
import json, sys, urllib.request
port = sys.argv[1]
base = f"http://127.0.0.1:{port}"
h = json.loads(urllib.request.urlopen(f"{base}/health").read())
assert h["status"] == "ok", h
req = urllib.request.Request(
    f"{base}/mcp",
    data=json.dumps({"jsonrpc":"2.0","id":99,"method":"bbb.stats"}).encode(),
    headers={"Content-Type":"application/json"},
)
m = json.loads(urllib.request.urlopen(req).read())
assert m["id"] == 99 and m["result"]["total_records"] >= 3, m
req2 = urllib.request.Request(
    f"{base}/v1/recall",
    data=json.dumps({"query":"SmokeNode","limit":5}).encode(),
    headers={"Content-Type":"application/json"},
)
r = json.loads(urllib.request.urlopen(req2).read())
assert len(r["hits"]) >= 1, r
print("HTTP OK")
PY
)"
echo "  $HTTP_RES"
kill "$SRV_PID" 2>/dev/null || true
wait "$SRV_PID" 2>/dev/null || true

echo "[smoke] 5. Unix domain socket JSON-RPC 2.0 (bbb serve --unix)"
SOCK_PATH="${TMPDIR}/bbb.sock"
"$BIN" --data "$TMPDIR" serve --unix "$SOCK_PATH" >/dev/null 2>&1 &
UNIX_PID=$!
trap 'kill "$UNIX_PID" 2>/dev/null || true; rm -rf "$TMPDIR"' EXIT

for _ in $(seq 1 30); do
    if [ -S "$SOCK_PATH" ]; then
        break
    fi
    sleep 0.1
done

UNIX_RES="$(python3 - "$SOCK_PATH" <<'PY'
import json, socket, sys
sock_path = sys.argv[1]
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(3.0)
s.connect(sock_path)
payload = (
    json.dumps({"jsonrpc":"2.0","id":101,"method":"memory.remember","params":{"content":"Unix socket smoke fact","subject":"Unix","predicate":"speaks","object":"ndjson-rpc"}}) + "\n"
    + json.dumps({"jsonrpc":"2.0","method":"notifications/initialized"}) + "\n"
    + json.dumps({"jsonrpc":"2.0","id":102,"method":"bbb.stats"}) + "\n"
)
s.sendall(payload.encode())
s.shutdown(socket.SHUT_WR)
data = b""
while True:
    chunk = s.recv(4096)
    if not chunk:
        break
    data += chunk
s.close()
lines = [l for l in data.decode().splitlines() if l.strip()]
assert len(lines) == 2, lines
r1 = json.loads(lines[0])
r2 = json.loads(lines[1])
assert r1["id"] == 101 and r1["result"]["tier"] == "semantic", r1
assert r2["id"] == 102 and r2["result"]["total_records"] >= 4, r2
print("UNIX OK")
PY
)"
echo "  $UNIX_RES"
kill "$UNIX_PID" 2>/dev/null || true
wait "$UNIX_PID" 2>/dev/null || true

echo "[smoke] ALL PASSED"
