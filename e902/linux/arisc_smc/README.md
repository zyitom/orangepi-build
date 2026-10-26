# arisc_smc — probe BL31's SIP SMC interface for the E902 SCP (sun60iw2 / A733)

Research module for the question: *what does BL31 (monitor.fex) actually do for
SMC 0x8000ff10 (`ARM_SVC_ARISC_STARTUP`), and what happens if Linux calls it at
runtime while the vendor SCP is already running?*

The BL31 side was reverse-engineered statically (disassembly in the session
scratchpad, `glm/smc-report.md`). Summary of what the handler at BL31
`0x4800ae88` does:

1. stores arg1 (a 32-bit pointer) verbatim into `RTC_RECORD` @ `0x0709010c`
   (the SCP reads it as its DTB/para base at its own boot);
2. `memcpy(0x00040000 <- 0x48100000, 0x28000)` — copies the SCP image from the
   **fixed** DRAM address `0x48100000` into CPUS SRAM (ARM `0x00040000` alias =
   E902 `0x40000000`), then `dc civac` flushes;
3. `RISCV_BGR` `0x0701021c = 0x00010003` (gates on, cfg-block reset de-assert);
4. reset PC `0x07032204 = 0x40004000`;
5. `0x07050008 |= 1` (R_CPUCFG+0x8, undocumented), `0x07010210 |= BIT(31)`
   (RISCV_24M_CLK gate), `0x50005120 &= ~1` (plain System RAM on this board —
   not a register, likely code carried over from another SoC). All five stores
   sit between the BL31 prints "set arisc reset to de-assert state" and "release
   arisc reset finish"; the likely core reset is **R_CPUCFG+0x8 bit0**, which
   Linux can read (reads 1 while the SCP runs, 2026-10-10). Whether non-secure
   writes to it take effect is untested. (Addresses corrected by hand after
   review: the generated analysis had misread them as 0x07058000 / 0x05005120.)
6. **waits forever** on the ARM msgbox (`0x0300406c/0x0300407c`) for the SCP's
   `AR100_STARTUP_NOTIFY` (type `0x90`) message, then replies and returns 0.

There is **no "already started" guard**: every call re-runs all of this, and
nothing re-asserts the core reset first — a second call corrupts the running
SCP's `.data` with fresh boot values (code bytes are identical as long as
`0x48100000` still holds the boot-time blob — that 16 MB region
(`0x48000000-0x49000000`) is `reserved-memory` in the board DT, so Linux
leaves it alone; verify with `busybox devmem 0x48100000` first). The wait in
step 6 never completes at runtime (the running SCP sent `0x90` once, at boot),
so the calling CPU is expected to hang in EL3. A *second* mode-2 call is worse:
step 2's follow-up copy (`0x48128000 -> 0x48100000`) already clobbered the DRAM
image head, so the next copy pushes garbage into SCP SRAM.

## Modes

| mode | action | SMC issued | risk |
|------|--------|-----------|------|
| 0 (default) | dump `E902_CFG 0x07032000..0x0703221f`, `RISCV_CLK 0x07010210`, `RISCV_BGR 0x0701021c`, `RTC_RECORD 0x0709010c` | none | none (read-only MMIO) |
| 1 | same dumps + SMC `0x8000ff42` | `0x8000ff42` | none — BL31 only *reads* thermal-sensor reg `0x07052008` and returns `((val & 0xf) == 8)`; no MMIO writes, no SCP, no msgbox, no wait |
| 2 | same dumps + SMC `0x8000ff10`, arg1 = phys addr of a zero-filled page with an `'ARSC'` marker at offset 0 | `0x8000ff10` | **board may hang** — see above |

Modes 1 and 2 are **refused** unless `confirm=1` is also passed.

`insmod` for mode 2 will most likely never return (CPU spinning in EL3).
Run it from a serial console, with nothing else depending on the board.
Recovery = **power cycle**. The SD card / boot medium is untouched.

Expected mode-1 output: `a0 = 1` if the thermal sensor block reports ready,
else `0` — any *returned* value proves the SMC entry path from Linux works.

## Build

```
cd e902/linux/arisc_smc
<path-to-kmake> -C <path-to-ksrc> M=$PWD modules
```

`kmake` is the cross wrapper (`ARCH=arm64 CROSS_COMPILE=aarch64-none-linux-gnu-`
with the host toolchain PATH) and `ksrc` the prepared, built kernel tree
(linux-6.6.98-rt58 for this board). Produces `arisc_smc.ko`.

## Load

```
sudo insmod arisc_smc.ko                  # mode 0: read-only dump
sudo insmod arisc_smc.ko mode=1 confirm=1 # THS probe SMC 0x8000ff42
sudo insmod arisc_smc.ko mode=2 confirm=1 # DANGEROUS: 0x8000ff10, see above
```

Watch `dmesg` / serial console. For mode 2, run `insmod` under `nohup`/from the
serial console so the expected hang does not take your shell with it.

## Notes

- arg2/arg3 of `0x8000ff10` are ignored by this BL31; the copied image always
  comes from `0x48100000`. Loading *custom* SCP firmware via this SMC would
  additionally require controlling DRAM at `0x48100000` (e.g. `memmap=`
  reservation), which this module does not attempt.
- The buffer passed as arg1 is only stored into `RTC_RECORD`; nothing reads it
  at runtime (the SCP consumed its boot-time value long ago). Its contents are
  a marker, not a real `dts_cfg_64` (field offsets of that struct are not in
  this repo; see `e902/doc/e902/BL31-PATH-RUNBOOK.md` for its u-boot layout).
