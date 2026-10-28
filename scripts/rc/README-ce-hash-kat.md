# ce-hash-kat-v8 — AF_ALG hash KAT for the sun60iw2 CE v5 hash path

Reproducible board-side KAT for the CE hash SG boundary / error-propagation
patch (userpatches/kernel/sun60iw2-current/0040-ce-hash-sg-boundary-error-
propagation.patch, SHA256 3ac6372ef41859e4715ba816ae73465cde41995579a271321
b292fcfec79384d).  **Hardware status: patch is in-tree and passed a private
AArch64 compile-only gate; the running board is still acl2 WITHOUT this
patch — no board KAT has been run and nothing is deployed.**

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
