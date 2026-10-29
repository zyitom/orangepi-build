# ce-hash-kat-v8 — AF_ALG hash KAT for the sun60iw2 CE v5 hash path

Reproducible board-side KAT for the CE hash SG boundary / error-propagation
patch (userpatches/kernel/sun60iw2-current/0040-ce-hash-sg-boundary-error-
propagation.patch, SHA256 3ac6372ef41859e4715ba816ae73465cde41995579a271321
b292fcfec79384d), followed by 0042 (full HMAC key-block DMA mapping).
**Zero3W board result, 2026-10-29: acl4, GNU build-ID
6287ca929d5ddc6a332d614578ec62d2911c7c31; 224 small + 80 large cases passed,
with no new kernel WARN/BUG/Oops.** A separate key-span experiment passed
160 cases with the original 30-byte key and 160 with its equivalent zero-
padded 64-byte key. This is the tested key/input matrix, not blanket crypto
API, export/import, long-key, or DMA portability certification.

The production config disables AF_ALG userspace modules. Board KATs temporarily
load the previously reviewed af_alg/algif_hash diagnostic modules with exact
hash/vermagic checks and unload them afterward; they are not installed into
/lib/modules. Missing AF_ALG now returns INCOMPLETE (exit 2). Diagnostic
module provenance is recorded in the handoff DIAG-BUILD-METADATA.md; hashes:
- af_alg.ko: 83cf1031eb6f2c82ddaca75cd3a01ccc5604666529246e135fd008925084727d
- algif_hash.ko: f2c3247b9df9e88afb6b3df318db2f42bc0ad1670a8293360578885027e132e8

Each live AF_ALG parent reserves a CE transform flow (four available). The
harness closes the reusable parent when changing algorithm, preserving
successive accepts within that algorithm. Keeping all eight parents open
caused a false EINVAL at the fifth algorithm; the mock suite now models the
four-flow limit and uses the real parent cleanup path.

## Drivers (bind exact names, no alias fallback)
ss-md5, ss-sha1, ss-sha224, ss-sha256, ss-sha384, ss-sha512,
ss-hmac-sha1, ss-hmac-sha256 (all ahash).  HMAC uses ALG_SET_KEY on the
parent BEFORE accept; KEY = `CE-KAT-v6-key-0123456789abcdef` (30 bytes,
non-secret fixed test value).  Missing required ss-* driver => INCOMPLETE
(exit 2), never a silent skip.

## Run
```
python3 scripts/rc/ce-hash-kat-v8.py                  # 224 small HW cases + oracle
python3 scripts/rc/ce-hash-kat-v8.py --large-only     # 80 large-SG cases (opt-in)
python3 scripts/rc/ce-hash-kat-v8.py --all            # small + software + large
python3 scripts/rc/ce-hash-kat-v8.py --all --dry-list # plan review, binds nothing
python3 scripts/rc/ce-hash-kat-v8.py --all --results /path/kat-v8-results.txt
```
Exit: 0 complete pass, 1 any FAIL (run stops, partial rows in --results),
2 incomplete (180 s budget / missing required driver / zero cases).
Small matrix: sizes 0/1/2/3/blk-1/blk/blk+1 (64 B and 128 B blocks) single +
1 B-chunk + (1,63,64,65)-chunk + the "ab"+"c" streamed-tail case, fresh and
reuse parent scopes counted separately.  Large matrix: all six sizes
32767..1048577 x {single send, chunk-4096, chunk-65536} plus 2 same-parent
reuse accepts per algorithm.  Per-case SIGALRM 8 s.  Capture WARN/dmesg
deltas with an external journal wrapper around the run.

`test_ce_hash_kat_v8_mock.py` is a socket-free guardrail suite for the
harness semantics (exit codes, FAIL-stop, MSG_TRUNC / short-write handling).
It is NOT board evidence and never touches AF_ALG.
