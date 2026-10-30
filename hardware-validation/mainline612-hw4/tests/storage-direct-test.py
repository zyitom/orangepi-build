#!/usr/bin/env python3
"""A temporary regular file, fsync, then aligned O_DIRECT reads and checksum."""
import hashlib
import json
import mmap
import os
import pathlib
import random
import struct
import sys
import time

d = pathlib.Path(sys.argv[1])
d.mkdir(parents=True, exist_ok=True)
p = d / 'validation-owned-payload.tmp'
size, block_size = 256 * 1024 * 1024, 1024 * 1024
stats = pathlib.Path('/sys/class/block/mmcblk0/stat')
before = [int(x) for x in stats.read_text().split()]
original = bytearray(random.Random(3588).randbytes(block_size))
expected = hashlib.sha256()
start = time.monotonic()
fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_CLOEXEC, 0o600)
try:
    for index in range(size // block_size):
        original[:8] = struct.pack('<Q', index)
        original[-8:] = struct.pack('<Q', index ^ 0xffffffffffffffff)
        view = memoryview(original)
        while view:
            n = os.write(fd, view)
            assert n > 0
            view = view[n:]
        expected.update(original)
    os.fsync(fd)
    os.posix_fadvise(fd, 0, size, os.POSIX_FADV_DONTNEED)
finally:
    os.close(fd)
write_seconds = time.monotonic() - start
actual = hashlib.sha256()
start = time.monotonic()
fd = os.open(p, os.O_RDONLY | os.O_DIRECT | os.O_CLOEXEC)
try:
    with mmap.mmap(-1, block_size) as aligned:
        remaining = size
        while remaining:
            n = os.readv(fd, [aligned])
            assert n == block_size, n
            actual.update(aligned)
            remaining -= n
finally:
    os.close(fd)
read_seconds = time.monotonic() - start
assert actual.digest() == expected.digest()
after = [int(x) for x in stats.read_text().split()]
assert (after[2] - before[2])*512 >= size
assert (after[6] - before[6])*512 >= size
r = {'result':'PASS','bytes':size,'regular_file_only':True,'distinct_block_indices':True,
     'write_fsync_seconds':write_seconds,'aligned_O_DIRECT_read_seconds':read_seconds,
     'sha256':actual.hexdigest(),'read_sectors_delta':after[2]-before[2],
     'write_sectors_delta':after[6]-before[6],
     'scope':'filesystem/SD transfer integrity, bypassing pagecache on reads; no full-capacity, power-cut or destructive raw-device test'}
p.unlink()
r['temporary_file_removed'] = True
(d/'result.json').write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps(r))
