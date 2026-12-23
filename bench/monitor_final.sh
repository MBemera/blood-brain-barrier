#!/bin/bash
cd "$(dirname "$0")"
for i in $(seq 1 240); do
  line="$(date +%T)"
  for p in 308079 370830 372624; do line="$line | $p $(awk '{print $14+$15}' /proc/$p/stat 2>/dev/null || echo dead)"; done
  line="$line | emb $(python3 -c "import sqlite3;print(sqlite3.connect('cache/embeddings.sqlite').execute('select count(*) from e').fetchone()[0])")"
  line="$line | $(ls -d /tmp/bbb-qa-langmem-* /tmp/bbb-qa-mem0-* /tmp/bbb-ret-langmem-* 2>/dev/null | xargs -r -n1 basename | tr '\n' ' ') | $(ls -t results | head -3 | tr '\n' ' ')"
  echo "$line"
  n=$(ps -o pid= -p 308079,370830,372624 | wc -l); [ "$n" = 0 ] && break
  sleep 60
done
