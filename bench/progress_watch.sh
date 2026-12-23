#!/bin/bash
cd "$(dirname "$0")"
for i in $(seq 1 "${1:-8}"); do
  d=$(ls -d /tmp/bbb-ret-mem0-* 2>/dev/null | head -1)
  n=$(python3 - "$d" <<'EOF'
import sqlite3,sys
try:
    c=sqlite3.connect('file:'+sys.argv[1]+'/mem0-history.db?mode=ro',uri=True,timeout=10)
    print(c.execute('select count(*) from history').fetchone()[0])
except Exception:
    print('x')
EOF
)
  e=$(python3 - <<'EOF'
import sqlite3
c=sqlite3.connect('file:cache/embeddings.sqlite?mode=ro',uri=True,timeout=30)
print(c.execute('select count(*) from e').fetchone()[0])
EOF
)
  alive=$(ps -o pid= -p 308079,315413 | tr '\n' ' ')
  echo "$(date +%T) mem0dir=$(basename "$d") hist=$n embcache=$e langmem=$(ls -d /tmp/bbb-qa-langmem-* 2>/dev/null | xargs -r -n1 basename | tr '\n' ' ') alive=[$alive] results=$(ls results | grep -E 'mem0_vectors_lme|qa_langmem_vectors|qa_mem0_vectors' | tr '\n' ' ')"
  sleep 30
done
