#!/usr/bin/env python3
"""Read-only Zero3W vendor-SCP identity/liveness check; never writes MMIO/media.

Run as root on the board, with the root disk explicitly named:
  python3 vendor-scp-check.py --boot-device /dev/mmcblk1 --seconds 10

Only the audited b51ac23b production image is supported. Unknown firmware is
INCOMPLETE, not a reason to guess SRAM symbols or probe the BL31 mailbox.
"""
import argparse
import contextlib
import hashlib
import json
import mmap
import os
from pathlib import Path
import re
import stat
import struct
import subprocess
import sys
import time

SCP_SHA = 'b51ac23bf400613dada82b83210f2c06379953f9d3c85162a0ccf0e4e3cd9656'
PKG_OFFSET = 0x1004000
SCP_LOAD = 0x40004000
SRAM_BASE, SRAM_SIZE = 0x40000, 0x34000
TEXT_START, TEXT_END = 0x128, 0xB000
TICK_GETTER = 0x4000546A
TICK_ISR = 0x400053C2


class IncompleteError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_exact(fd, count, offset):
    data = os.pread(fd, count, offset)
    require(len(data) == count, 'short read at %#x' % offset)
    return data


def parse_package(fd):
    header = read_exact(fd, 64, PKG_OFFSET)
    magic, checksum = struct.unpack_from('<II', header, 0x10)
    count, length = struct.unpack_from('<II', header, 0x20)
    require(magic == 0x89119800, 'not a sunxi boot package')
    require(0 < count <= 32 and 64 + count * 0x170 <= length <= 0x800000
            and length % 4 == 0, 'invalid boot package bounds')
    package = read_exact(fd, length, PKG_OFFSET)
    need = (sum(struct.unpack('<%dI' % (length // 4), package))
            - checksum + 0x5F0A6C39) & 0xFFFFFFFF
    require(need == checksum, 'boot package checksum failed')
    items, payloads = [], []
    for index in range(count):
        entry = package[64 + index * 0x170:64 + (index + 1) * 0x170]
        name = entry[:64].split(b'\0')[0].decode('ascii')
        offset, size = struct.unpack_from('<II', entry, 64)
        require(offset >= 64 + count * 0x170 and offset + size <= length,
                'invalid item bounds')
        data = package[offset:offset + size]
        items.append(dict(name=name, offset=hex(PKG_OFFSET + offset),
                          size=size, sha256=sha(data)))
        if name == 'scp':
            payloads.append(data)
    require(len(payloads) == 1, 'no unique SCP item')
    return dict(checksum_ok=True, sha256=sha(package), size=length,
                items=items), payloads[0]


def signed(value, bits):
    return value - (1 << bits) if value & (1 << (bits - 1)) else value


def tick_address(payload):
    """Decode the real b51 getter/ISR; do not reuse a different ELF's BSS."""
    if sha(payload) != SCP_SHA:
        raise IncompleteError('unsupported SCP identity (no MMIO accessed)')
    off = TICK_GETTER - SCP_LOAD
    auipc, load = struct.unpack_from('<II', payload, off)
    ret = struct.unpack_from('<H', payload, off + 8)[0]
    require(auipc & 0xFFF == 0x517 and load & 0xFFFFF == 0x52503
            and ret == 0x8082, 'unexpected tick getter instructions')
    addr = (TICK_GETTER + signed(auipc & 0xFFFFF000, 32)
            + signed(load >> 20, 12)) & 0xFFFFFFFF
    off = TICK_ISR - SCP_LOAD
    auipc, addi = struct.unpack_from('<II', payload, off)
    require(auipc & 0xFFF == 0x717 and addi & 0xFFFFF == 0x70713,
            'unexpected tick ISR address instructions')
    isr_addr = (TICK_ISR + signed(auipc & 0xFFFFF000, 32)
                + signed(addi >> 20, 12)) & 0xFFFFFFFF
    require(addr == isr_addr == 0x4002C7C0, 'getter/ISR tick address mismatch')
    require(payload[off + 8:off + 22].hex() ==
            '1c43511122c226c006c485071cc3', 'unexpected tick ISR increment')
    return addr


@contextlib.contextmanager
def mapped_words(fd, address, size):
    with mmap.mmap(fd, size, flags=mmap.MAP_SHARED, prot=mmap.PROT_READ,
                   offset=address) as mapping:
        words = memoryview(mapping).cast('I')
        try:
            yield words
        finally:
            words.release()


def counter(words):
    # Native aligned 32-bit loads, high/low/high. Never read a mailbox FIFO.
    for _ in range(100):
        high, low = words[1], words[0]
        if words[1] == high:
            return high << 32 | low
    raise ValueError('timestamp could not be read consistently')


def measure(samples, field, bits, expected, quantization):
    first, last = samples[0], samples[-1]
    elapsed_min = (last['before_raw_ns'] - first['after_raw_ns']) / 1e9
    elapsed_max = (last['after_raw_ns'] - first['before_raw_ns']) / 1e9
    require(elapsed_min > 0, 'overlapping measurement brackets')
    delta = (last[field] - first[field]) & ((1 << bits) - 1)
    low, high = delta / elapsed_max, delta / elapsed_min
    # 1000 ppm tolerance plus the software tick's one-period quantization.
    margin = expected * .001 + quantization / elapsed_min
    consecutive = [((b[field] - a[field]) & ((1 << bits) - 1))
                   for a, b in zip(samples, samples[1:])]
    monotonic = all(0 < value < (1 << (bits - 1)) for value in consecutive)
    return dict(delta=delta, elapsed_s=(elapsed_min + elapsed_max) / 2,
                hz=delta / ((elapsed_min + elapsed_max) / 2),
                hz_bounds=[low, high], expected_hz=expected,
                tolerance_hz=margin, advancing_every_sample=monotonic,
                passed=monotonic and low - margin <= expected <= high + margin)


def run(args):
    require(sys.byteorder == 'little' and struct.calcsize('I') == 4,
            'requires native little-endian 32-bit words')
    model = Path('/proc/device-tree/model').read_bytes().rstrip(b'\0').decode()
    compatible = Path('/proc/device-tree/compatible').read_bytes().split(b'\0')
    # This BSP retains misleading vendor model/compatible strings. Require the
    # actual project release identity AND SoC; do not rely on its "4-pro" label.
    release = Path('/etc/orangepi-release').read_text().splitlines()
    if ('BOARD=orangepizero3w' not in release or
            b'arm,sun60iw2p1' not in compatible):
        raise IncompleteError('not the audited Zero3W installation/SoC')
    source = subprocess.check_output(['findmnt', '-n', '-o', 'SOURCE', '/'],
                                     text=True).strip()
    match = re.fullmatch(r'(/dev/mmcblk[0-9]+)p[0-9]+', source)
    if not (match and str(Path(args.boot_device).resolve()) == match[1]):
        raise IncompleteError('explicit boot disk does not match the running root disk')
    boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    fd = os.open(args.boot_device, os.O_RDONLY)
    try:
        require(stat.S_ISBLK(os.fstat(fd).st_mode), 'boot device is not a block device')
        package, payload = parse_package(fd)
        tick = tick_address(payload)  # Fail closed BEFORE mapping any MMIO.
    finally:
        os.close(fd)
    result = dict(model=model, compatible=[x.decode() for x in compatible if x],
                  board_release='orangepizero3w', boot_id=boot_id, kernel=os.uname().release,
                  boot_device=args.boot_device, package=package,
                  scp_sha256=sha(payload), tick_e902=hex(tick),
                  tick_arm_phys=hex(SRAM_BASE + tick - 0x40000000),
                  access='O_RDONLY; MAP_SHARED|PROT_READ; no MMIO/media writes',
                  scope='SCP timer ISR liveness, not arbitrary RPC/DRDY/deep standby')
    fd = os.open('/dev/mem', os.O_RDONLY | os.O_SYNC)
    try:
        with mapped_words(fd, SRAM_BASE, SRAM_SIZE) as sram, \
                mapped_words(fd, 0x08010000, 4096) as timestamp:
            start, end = 0x4000 + TEXT_START, 0x4000 + TEXT_END
            text = b''.join(sram[i // 4].to_bytes(4, 'little')
                            for i in range(start, end, 4))
            result['loaded_text'] = dict(e902_start=hex(SCP_LOAD + TEXT_START),
                                        bytes=len(text), sha256=sha(text),
                                        matches_boot_payload=text == payload[TEXT_START:TEXT_END])
            require(result['loaded_text']['matches_boot_payload'],
                    'loaded immutable text does not match boot package')
            rings = []
            for i in range(0, len(sram) - 520 + 1, 16):
                if (sram[i] == 0x53595244 and sram[i + 1] == 1
                        and sram[i + 2] == 0x40000000 + i * 4
                        and sram[i + 3] == 256):
                    rings.append(dict(e902_address=hex(0x40000000 + i * 4),
                                      header=[sram[i + j] for j in range(8)]))
            result['drdy'] = dict(status='NOT_DEPLOYED' if not rings else 'PRESENT_UNTESTED',
                                  headers=rings)
            ts_sysfs = Path('/sys/bus/platform/devices/8010000.amp-timestamp')
            freqid = int((ts_sysfs / 'freqid').read_text())
            result['timestamp_freqid_hz'] = freqid
            require(freqid == 24000000, 'unexpected timestamp driver frequency')
            samples = []
            deadline = time.monotonic() + args.seconds
            while True:
                before = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
                sample = dict(tick=sram[(tick - 0x40000000) // 4],
                              counter=counter(timestamp), before_raw_ns=before,
                              after_raw_ns=time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))
                c0 = counter(timestamp)
                sys_counter = int((ts_sysfs / 'counter').read_text())
                c1 = counter(timestamp)
                u0 = counter(timestamp) // 24
                sys_usec = int((ts_sysfs / 'usec').read_text())
                u1 = counter(timestamp) // 24
                sample.update(sysfs_counter_bracket_ok=c0 <= sys_counter <= c1,
                              sysfs_usec_bracket_ok=u0 <= sys_usec <= u1)
                samples.append(sample)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(.5, remaining))
            result['samples'] = samples
            result['scp_tick'] = measure(samples, 'tick', 32, 100, 2)
            result['shared_timestamp'] = measure(samples, 'counter', 64, 24e6, 2)
            result['shared_timestamp']['is_scp_execution_proof'] = False
            result['sysfs_brackets_passed'] = all(
                s['sysfs_counter_bracket_ok'] and s['sysfs_usec_bracket_ok'] for s in samples)
    finally:
        os.close(fd)
    require(Path('/proc/sys/kernel/random/boot_id').read_text().strip() == boot_id,
            'boot identity changed')
    result['passed'] = (result['scp_tick']['passed'] and result['shared_timestamp']['passed']
                        and result['sysfs_brackets_passed'])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--boot-device', required=True)
    parser.add_argument('--seconds', type=float, default=10)
    args = parser.parse_args()
    if not 2 <= args.seconds <= 60:
        parser.error('seconds must be finite and between 2 and 60')
    try:
        result = run(args)
    except (OSError, IncompleteError, subprocess.SubprocessError) as error:
        print(json.dumps(dict(status='INCOMPLETE', error=str(error)), indent=2))
        return 2
    except ValueError as error:
        print(json.dumps(dict(status='FAIL', error=str(error)), indent=2))
        return 1
    print(json.dumps(result, indent=2))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    sys.exit(main())
