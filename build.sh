#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

export PATH="$HOME/.blood/bin:$PATH"

# Optional local linker (only used if it exists and BLOOD_CC is not set).
if [ -z "${BLOOD_CC:-}" ] && [ -x "$HOME/.blood/bin/blood-cc-lld" ]; then
    export BLOOD_CC="$HOME/.blood/bin/blood-cc-lld"
fi

if ! command -v blood >/dev/null 2>&1; then
    echo "error: 'blood' not found. Install Blood 0.0.19 and add ~/.blood/bin to PATH." >&2
    exit 1
fi

mkdir -p bin

echo "[build] Building release binary bin/blood-brain-barrier..."
blood build --release --opt z --lto thin bbb.main -o bin/blood-brain-barrier
if command -v strip >/dev/null 2>&1; then strip -s bin/blood-brain-barrier || true; fi
ln -sfn blood-brain-barrier bin/bbb

echo "[build] Building C shared library bin/libbbb.so..."
blood build --release --opt z --lto thin bbb --emit cdylib --emit-header bin/bbb.h -o bin/libbbb.so
if command -v strip >/dev/null 2>&1; then strip -s bin/libbbb.so || true; fi

ls -lh bin/blood-brain-barrier bin/bbb bin/libbbb.so bin/bbb.h
echo "[build] Done."
