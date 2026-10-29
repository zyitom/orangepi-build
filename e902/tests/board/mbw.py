# Historical experimental-firmware test. Vendor SCP/BL31 owns channel 3;
# the old heartbeat address is not valid for the production vendor firmware.
import os as _guard_os
import sys as _guard_sys
if _guard_os.environ.get("E902_LEGACY_UNSAFE_ACK") != "isolated-experimental-scp-no-bl31":
    _guard_sys.exit("REFUSED: experimental SCP only; may hang vendor SCP/BL31. "
                    "Use vendor-scp-check.py for the production read-only test. "
                    "See tests/board/README.md before isolated lab use.")

import mmap,os,sys
fd=os.open("/dev/mem",os.O_RDWR|os.O_SYNC)
m=mmap.mmap(fd,4096,offset=0x07094000); v=memoryview(m).cast('I')
print("status before", v[0x6C//4]&0xF)
v[0x7C//4]=int(sys.argv[1],0)   # single 32-bit store
print("wrote", sys.argv[1])
