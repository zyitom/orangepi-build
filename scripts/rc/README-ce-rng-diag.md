# ce-rng-diag (v2) — gated board verifier for the CE v5 RNG length/error contract

Companion tool to the 0045 patch
(`userpatches/kernel/sun60iw2-current/0045-ce-v5-rng-reject-overlimit-and-error-propagation.patch`,
Zero3W board-verified 2026-10-30 on acl6). Source: `scripts/rc/ce-rng-diag-board.c`.
**Only this v2 (identity gate + safe contract gate + opt-in probes) is distributed.** A v1
build without runtime gates existed during the session and is retained only as evidence
(`ce-rng-diag-v1-UNSAFE-no-gate.ko.evidence`, SHA256 `582ae8ad…`); never load it — its first
case was an over-limit request that on a pre-0045 kernel would have exercised the known
heap-OOB read.

Out-of-tree diagnostic module: insmod, read dmesg, rmmod. **Never install into /lib/modules**
(same rule as the af_alg/algif_hash diagnostics in `README-ce-hash-kat.md`).

## What it verifies (0045 scope only)

- Over-limit and aligned-length-overflow requests are rejected with `-EOVERFLOW` before any
  allocation/DMA: prng 8193/8192/8181 (aligned 8200 > SS_RNG_MAX_LEN; PRNG max is
  floor(8192/20)*20 = 8180) and trng 8193 (aligned 8224).
- Max-acceptable requests succeed with the crypto_rng_generate contract return value **0**
  (prng 8180, trng 8192), data actually written; dlen == 0 returns 0.
- Rejected requests leave the caller's (poisoned) output buffer untouched.
- PRNG liveness after `crypto_rng_reset()` seeding with `crypto_rng_seedsize()` (24) bytes of a
  public fixed pattern; two consecutive 256-byte generations must differ. If they do not, it is
  recorded as a separate legacy PRNG observation — **not** a 0045 failure. No statistical or
  cryptographic-quality claim is made for either RNG.

## Runtime gates (all three must pass before any over-limit call)

1. **Compiled-in kernel identity.** `EXPECTED_UTS_VERSION` is a `#define` in the source, taken
   from the *target kernel's* `include/generated/utsversion.h` at module build time and compared
   with `utsname()->version` on load. A mismatch refuses the dangerous probes outright; there is
   **no parameter that can re-enable them** — rebinding identity means editing the constant and
   rebuilding, which is intentional: the module is bound to one exact kernel build.
2. **Safe contract gate.** One 1-byte `ss-trng` request runs first: the fixed driver returns 0,
   a pre-0045 driver returned dlen (=1). Any nonzero rc aborts the run before any over-limit call.
3. **Opt-in.** Over-limit probes run only with `insmod ce-rng-diag.ko probes=1` AND gates 1+2
   passing. Without the parameter the module reports `RESULT GATES-ONLY`.

## Build (out-of-tree, arm64, vermagic must match the running kernel exactly)

On the build host, with the prepared kernel tree (same tree/vermagic as the deployed kernel,
e.g. the zero3w-build snapshot used for the acl6 Image):

```sh
DM=<staging-dir>
cp <kernel-tree>/crypto/af_alg.c <kernel-tree>/crypto/algif_rng.c <kernel-tree>/crypto/algif_hash.c $DM/
cp scripts/rc/ce-rng-diag-board.c $DM/ce-rng-diag.c
printf 'obj-m += af_alg.o algif_rng.o algif_hash.o ce-rng-diag.o\n' > $DM/Makefile
# af_alg/algif_* are optional here (needed only if the production config builds them as
# modules and they are not already available); ce-rng-diag only requires the kernel tree.
make -C <kernel-tree> M=$DM LOCALVERSION=-sun60iw2 modules -j4
modinfo -F vermagic $DM/ce-rng-diag.ko   # must equal the target kernel's vermagic
sha256sum $DM/ce-rng-diag.ko
```

acl6 reference build (Zero3W, 2026-10-30):
`ce-rng-diag.ko` SHA256 `83d94288876652212accd0f80c577ef39a13418b7a0038ed68345873aadc0058`,
vermagic `6.6.98-rt58-sun60iw2 SMP preempt_rt mod_unload aarch64`,
compiled `UTS_VERSION "#11 SMP PREEMPT_RT Thu Oct 29 19:31:01 UTC 2026"`.

**Rebuilding for a different kernel:** read the new tree's
`include/generated/utsversion.h` (`UTS_VERSION`, e.g. `#12 SMP PREEMPT_RT <date>`) and update
`EXPECTED_UTS_VERSION` in `ce-rng-diag-board.c` before rebuilding. If the running kernel's
`uname -v` does not match the module's compiled constant, the module will refuse the probes —
that is the designed behavior, do not work around it.

## Load / run / unload (root required; no credentials are embedded in any committed file)

```sh
sha256sum ce-rng-diag.ko                     # confirm the expected build
uname -v                                     # must match the compiled UTS_VERSION
insmod ./ce-rng-diag.ko probes=1
dmesg | grep "ce-rng-diag:"                  # gate lines, per-case OK/FAIL, RESULT line
rmmod ce-rng-diag
```

Reference result on acl6 #11 (2026-10-30, boot_id `e6b50e20…`, full log in the ce-followup
evidence): gate1 identity OK, gate2 `trng dlen=1 rc=0`; probes: prng 8193/8192/8181 and trng
8193 → `rc=-75` (EOVERFLOW) rejected without writing; prng 8180 and trng 8192 → `rc=0` with
data; prng dlen=0 → `rc=0`; seeded liveness outputs differ; `RESULT PASS fails=0`. Exit code of
`insmod` is 0 only when `fails == 0` (a failing run still logs its RESULT line).

Failure semantics: every mismatched expectation is logged as `ce-rng-diag: FAIL …` and counted;
`RESULT FAIL fails=N` with `insmod` returning `-EINVAL`. A gate failure logs `gate1 MISMATCH`
or `gate2 FAIL … kernel appears PRE-0045, over-limit probes refused` and no over-limit request
is ever issued.

## Related, pre-existing, NOT verified or fixed by 0045 (do not extrapolate)

- `ce_trng_get_random()` (hwrng path): map/unmap direction mismatch, missing unmap and a
  double `dma_pool_free()` on its timeout path.
- Unchecked `dma_map_single()` return values and CE ERR register not translated into request
  errors in the same file.
- PRNG/TRNG statistical quality and entropy strength.
