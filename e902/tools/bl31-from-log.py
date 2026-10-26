#!/usr/bin/env python3
"""bl31-from-log.py <e902.log> <out.bin> -- rebuild the BL31 image the debug
SCP dumped from DRAM ("D <addr> <8 hex words>" lines, patches-debug/0007)."""
import re
import struct
import sys

words = {}
for line in open(sys.argv[1], 'rb').read().decode('latin1').splitlines():
    m = re.search(r'\bD ([0-9A-Fa-f]{8})((?: [0-9A-Fa-f]{1,8}){8})\s*$', line)
    if m:
        a = int(m.group(1), 16)
        for i, w in enumerate(m.group(2).split()):
            words[a + 4 * i] = int(w, 16)
if not words:
    sys.exit('no dump lines')
lo, hi = min(words), max(words) + 4
missing = [a for a in range(lo, hi, 4) if a not in words]
out = b''.join(struct.pack('<I', words.get(a, 0)) for a in range(lo, hi, 4))
open(sys.argv[2], 'wb').write(out)
print('%x..%x, %d bytes, %d words missing' % (lo, hi, len(out), len(missing)))
