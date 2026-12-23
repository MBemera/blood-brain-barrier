#!/usr/bin/env python3
"""Smoke test for Blood Brain Barrier C shared library (bin/libbbb.so) via ctypes."""

import ctypes
import json
import os
import sys
import tempfile

LIB_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "bin", "libbbb.so")
)


def main() -> int:
    if not os.path.exists(LIB_PATH):
        print(f"ERROR: {LIB_PATH} not found; run ./build.sh first", file=sys.stderr)
        return 1

    lib = ctypes.CDLL(LIB_PATH)

    # @export("bbb_open") fn bbb_open(data_dir: [u8]) -> u64
    # Blood slices pass as (const uint8_t *ptr, size_t len)
    lib.bbb_open.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
    lib.bbb_open.restype = ctypes.c_uint64

    # @export("bbb_call") fn bbb_call(handle: u64, req: [u8], mut out_len: u64) -> MutPtr<u8>
    lib.bbb_call.argtypes = [
        ctypes.c_uint64,
        ctypes.c_char_p,
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_uint64),
    ]
    lib.bbb_call.restype = ctypes.c_void_p

    # @export("bbb_free") fn bbb_free(ptr: MutPtr<u8>)
    lib.bbb_free.argtypes = [ctypes.c_void_p]
    lib.bbb_free.restype = None

    # @export("bbb_close") fn bbb_close(handle: u64)
    lib.bbb_close.argtypes = [ctypes.c_uint64]
    lib.bbb_close.restype = None

    def rpc(handle: int, payload: dict) -> dict:
        raw = json.dumps(payload).encode("utf-8")
        out_len = ctypes.c_uint64(0)
        ptr = lib.bbb_call(handle, raw, len(raw), ctypes.byref(out_len))
        assert ptr, f"bbb_call returned NULL for {payload}"
        try:
            data = ctypes.string_at(ptr, out_len.value).decode("utf-8")
        finally:
            lib.bbb_free(ptr)
        return json.loads(data)

    with tempfile.TemporaryDirectory(prefix="bbb-capi-") as tmpdir:
        d_bytes = tmpdir.encode("utf-8")
        handle = lib.bbb_open(d_bytes, len(d_bytes))
        assert handle != 0, "bbb_open returned 0"
        try:
            # 1. Remember a semantic fact
            r1 = rpc(
                handle,
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "memory.remember",
                    "params": {
                        "content": "Blood 0.0.19 supports linear types and algebraic effects",
                        "subject": "Blood",
                        "predicate": "supports",
                        "object": "linear types",
                        "scope": {"project": "bbb"},
                    },
                },
            )
            assert "result" in r1 and r1["result"]["id"], f"unexpected r1: {r1}"
            first_id = r1["result"]["id"]

            # 2. Contradictory update supersedes previous record without deleting history
            r2 = rpc(
                handle,
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "memory.remember",
                    "params": {
                        "content": "Blood 0.0.19 supports linear types, effects, and cdylib",
                        "subject": "Blood",
                        "predicate": "supports",
                        "object": "linear types and cdylib",
                        "scope": {"project": "bbb"},
                    },
                },
            )
            assert first_id in r2["result"]["superseded_ids"], f"expected supersede: {r2}"

            # 3. Recall
            r3 = rpc(
                handle,
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "memory.recall",
                    "params": {"query": "Blood linear types cdylib", "limit": 5},
                },
            )
            hits = r3["result"]["hits"]
            assert len(hits) >= 1, f"expected hits: {r3}"
            assert hits[0]["record"]["object"] == "linear types and cdylib"

            # 4. Stats
            r4 = rpc(handle, {"jsonrpc": "2.0", "id": 4, "method": "bbb.stats"})
            assert r4["result"]["total_records"] >= 2
            assert r4["result"]["active_records"] >= 1
            assert len(r4["result"]["merkle_root"]) == 64

            print(
                f"capi_smoke OK: id={first_id[:12]}.. hits={len(hits)} "
                f"merkle={r4['result']['merkle_root'][:12]}.."
            )
        finally:
            lib.bbb_close(handle)

    return 0


if __name__ == "__main__":
    sys.exit(main())
