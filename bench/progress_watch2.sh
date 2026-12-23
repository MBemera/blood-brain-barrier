#!/bin/bash
cd "$(dirname "$0")"
for i in $(seq 1 "${1:-16}"); do
  alive=$(ps -eo pid,cmd | grep -E 'run_(qa|retrieval)' | grep -v grep | awk '{print $1, $3, $4, $5, $6, $7}' | tr '\n' ';')
  echo "$(date +%T) alive: $alive | langmemQA: $(ls -d /tmp/bbb-qa-langmem-* 2>/dev/null | xargs -r -n1 basename | tr '\n' ' ') | mem0QA: $(ls -d /tmp/bbb-qa-mem0-* 2>/dev/null | wc -l) | newest: $(ls -t results | head -2 | tr '\n' ' ')"
  [ -z "$alive" ] && break
  sleep 30
done
