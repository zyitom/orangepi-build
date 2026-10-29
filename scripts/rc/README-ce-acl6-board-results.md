# CE 0045/0046 acl6 board results (Zero3W, 2026-10-30) — non-sensitive summary

Reproducible-summary of the acl6 closure for the 0045/0046 patches. Full evidence
(including pre-fix reproduction, host ASAN/extracted-logic harnesses, and every
intermediate hash) lives in the session evidence tree
`/home/zyi/.local/state/zcode-build-host/a733-codex-20261030T1740Z/ce-followup/`
(REPORT.md / results.json); this file carries only what is needed to re-run the checks.

## Deployment

- Kernel: `6.6.98-rt58-sun60iw2 #11` (patches 0045+0046), ordinary deb update,
  no SD/boot0/SCP/DTS write. boot_id `e6b50e20-f681-40c3-a652-7742f10ea309`.
- Running GNU build-id `99ae36d95b3fc8ba488f52faf9e3fbd31e643d0c`, verified against
  the installed /boot/vmlinux embedded note (raw Image: the "GNU"+build-id byte
  pattern occurs exactly once).
- deb on Orin `zero3w-build/output/ce45-20261029T193049Z/…acl6_arm64.deb`
  (`c66d3565…`); new Image `fc159cc6…`, new System.map `8265164b…`.
  Only config `706361e6…` is byte-identical to acl5. Rollback backup on the board
  `/root/kernel-backup-pre-acl6-20261029T193554Z/` with the version-verified
  acl5 deb (`33ed51d3…`, payload vmlinux `f9f25b52…` == backed-up vmlinux).

## Checks (all executed on the board unless marked host-only)

| check | tool | result |
|---|---|---|
| HMAC setkey, pre-fix (acl5) | `ce-hmac-setkey-probe-v1.py --expect-mode pre` | 16/16 rows as predicted for the unfixed driver: 65/128 B keys → digest mismatch; 131 B → setsockopt errno 12 (ENOMEM); same-parent rekey → errno 16 (crypto-core refcnt EBUSY, identical for generic hmac(sha1)) |
| HMAC setkey, post-fix (acl6) | `--expect-mode post` | 16/16 PASS: keys 0/4/30/64/65/128/131 B on ss-hmac-sha1 and ss-hmac-sha256 all match the hashlib RFC oracle; rekey EBUSY unchanged (documented core-level constraint) |
| hash KAT regression | `ce-hash-kat-v8.py` | pass=239 fail=0 skip=1 (historical md5-generic), both acl5 baseline and acl6 post |
| RNG length/error contract | `ce-rng-diag-board.c` v2, probes=1 | gate1 (UTS identity) OK, gate2 (trng dlen=1 rc=0) OK; prng 8193/8192/8181 and trng 8193 → rc=-75 (EOVERFLOW) with zero output writes; prng 8180, trng 8192 → rc=0 with data; dlen=0 → rc=0; seeded liveness outputs differ; RESULT PASS |
| AF_ALG rng functional | recvmsg-size semantics | ss-prng 128 B, ss-trng 64 B exact |
| kernel stability | journalctl | 0 WARN/BUG/Oops across all phases; diagnostic modules (af_alg/algif_hash/algif_rng/ce-rng-diag) loaded ad hoc and unloaded; never in /lib/modules |
| short functional regression | existing board tools | GPU glmark2-es2-wayland `-b build --validate` Success, GL_RENDERER zink/PowerVR BXM (no llvmpipe); AR0234 H264 + H265 30 frames VE encode rc=0 (service stopped/restarted, active after); NPU dual-image golden SHA `64d7acd8…` / `4148e358…` exact match |

Host-only (never board evidence): ASAN extraction of the old `ss_rng_start` copy
loop (`heap-buffer-overflow READ of size 20000 from 8192`), extracted-logic
boundary suites, and the RFC HMAC vector harness (56/56). Over-limit RNG requests
were never issued against the pre-fix driver on the board.

## Not verified / out of scope

Same-tfm rekey stale-tail defect is unreachable through AF_ALG on 6.6 (core
refcnt EBUSY after accept; driver NEW_KEY EBUSY before accept) — host-harness +
code-audit only. Pre-existing unfixed: `ce_trng_get_random()` map/unmap direction
mismatch and timeout-path missing unmap + double `dma_pool_free`; unchecked
`dma_map_single()` returns; CE ERR register not propagated as request errors.
PRNG/TRNG statistical quality not certified. 0044 MMC DMA stop-condition and
DRDY board items retain their separate review boundaries.
