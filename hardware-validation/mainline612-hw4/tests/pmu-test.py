#!/usr/bin/env python3
"""Count real CPU PMU and DDR PMU events through perf_event_open (aarch64)."""
import ctypes
import fcntl
import json
import os
import pathlib
import platform
import struct

assert platform.machine() == "aarch64"
libc = ctypes.CDLL(None, use_errno=True)
libc.syscall.restype = ctypes.c_long
OUT = pathlib.Path(os.environ.get("PMU_TEST_OUTPUT_DIR", "/home/orangepi/hw-verify-20261027/pmu"))
OUT.mkdir(parents=True, exist_ok=True)


def event(kind, config, pid, cpu, user_only=False):
    flags = 1 | ((1 << 5) | (1 << 6) if user_only else 0)
    attr = ctypes.create_string_buffer(struct.pack("IIQQQQQ", kind, 128, config, 0, 0, 0, flags).ljust(128, b"\0"))
    fd = libc.syscall(ctypes.c_long(241), ctypes.byref(attr), ctypes.c_int(pid),
                      ctypes.c_int(cpu), ctypes.c_int(-1), ctypes.c_ulong(0))
    if fd < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return fd


def enable(fds):
    for fd in fds:
        fcntl.ioctl(fd, 0x2403, 0)  # PERF_EVENT_IOC_RESET
        fcntl.ioctl(fd, 0x2400, 0)  # PERF_EVENT_IOC_ENABLE


def finish(fds):
    values = []
    for fd in fds:
        fcntl.ioctl(fd, 0x2401, 0)  # PERF_EVENT_IOC_DISABLE
        values.append(struct.unpack("Q", os.read(fd, 8))[0])
        os.close(fd)
    return values


original_affinity = os.sched_getaffinity(0)
cpus = []
try:
    for cpu in range(8):
        os.sched_setaffinity(0, {cpu})
        midr = int(pathlib.Path(f"/sys/devices/system/cpu/cpu{cpu}/regs/identification/midr_el1").read_text(), 0)
        part = (midr >> 4) & 0xfff
        pmu_name = {0xd05: "armv8_cortex_a55", 0xd0b: "armv8_cortex_a76"}[part]
        pmu_type = int(pathlib.Path(f"/sys/bus/event_source/devices/{pmu_name}/type").read_text())
        # Explicit PMU selection matters on this heterogeneous SoC: a generic
        # task event can select the other cluster's PMU and never be scheduled.
        # ARM PMUv3 architectural events: CPU_CYCLES=0x11, INST_RETIRED=0x08.
        fds = [event(pmu_type, n, 0, -1, True) for n in (0x11, 0x08)]
        enable(fds)
        value = 0
        for i in range(200000):
            value = (value * 1664525 + i + 1013904223) & 0xffffffff
        cycles, instructions = finish(fds)
        assert cycles > 10000 and instructions > 10000, (cpu, cycles, instructions)
        cpus.append({"cpu": cpu, "pmu": pmu_name, "cycles": cycles, "instructions": instructions,
                     "work_checksum": value, "result": "PASS"})
finally:
    os.sched_setaffinity(0, original_affinity)

pmu = pathlib.Path("/sys/bus/event_source/devices/rockchip_ddr")
kind = int((pmu / "type").read_text())
cpu = int((pmu / "cpumask").read_text().strip().split(",")[0].split("-")[0])
names = ["cycles", "read-bytes", "write-bytes"]
configs = [int((pmu / "events" / name).read_text().strip().split("=")[1], 0) for name in names]
fds = [event(kind, n, -1, cpu) for n in configs]
a = ctypes.create_string_buffer(32 * 1024 * 1024)
b = ctypes.create_string_buffer(32 * 1024 * 1024)
ctypes.memset(a, 0x5a, len(a))
enable(fds)
for _ in range(16):
    ctypes.memmove(b, a, len(a))
counts = finish(fds)
assert all(n > 0 for n in counts), counts
assert b.raw[:32] == b"\x5a" * 32
ddr = {name: {"raw_count": count} for name, count in zip(names, counts)}
for name in names[1:]:
    scale = float((pmu / "events" / (name + ".scale")).read_text())
    ddr[name]["scale"] = scale
    ddr[name]["unit"] = (pmu / "events" / (name + ".unit")).read_text().strip()
    ddr[name]["scaled_value"] = ddr[name]["raw_count"] * scale

result = {"result": "PASS", "boot_id": pathlib.Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
          "cpu_pmu": cpus, "ddr_pmu": ddr, "ddr_counter_cpu": cpu,
          "scope": "Hardware counting sanity under known CPU and memory workloads; no counter accuracy calibration or throughput benchmark."}
(OUT / "result.json").write_text(json.dumps(result, indent=2) + "\n")
print(json.dumps(result))
