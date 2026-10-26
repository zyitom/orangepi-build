#!/usr/bin/env python3
"""scp-addrmap-boot0.py <scp.elf> <scp.bin> -- make the arisc libdram program
boot0's DRAM address map for LPDDR5 (patches the linked SCP image in place).

boot0's libdram and the closed arisc libdram (libar100s.a) derive different
address maps from the same parameter set. mctl_com_set_controller_address_map
has four "dram_type == 9 (LPDDR5)" special cases that boot0's library does
not have; for the Zero 3W's para1 = 0xa0fa they give, at 0x0a130000:

           +0x0c     +0x10     +0x14     +0x18
  arisc  003f0808  00000901  1f010101  01010100
  boot0  003f0909  00000101  1f020202  02020200

DRAM is laid out by boot0, so after a deep-standby restore every 64-byte
block of memory sat somewhere else and CPU0 resumed into scrambled BL31 code
(board tests 2026-10-09/10). The address-map registers are locked once the
controller is up, so they cannot be fixed afterwards: each of the four type
checks ("bne <type>, 9, <non-LPDDR5 path>") is turned into an unconditional
jump to the non-LPDDR5 path. Every instruction word is verified first, and
the image is left untouched if any of them differs.

The branches carry link-time relocations inside libar100s.a, so this has to
run on the linked image, not on the archive.
"""
import struct
import subprocess
import sys

FUNC = 'mctl_com_set_controller_address_map'
LOAD = 0x40004000
# (offset in FUNC, expected bne word, target offset in FUNC, register written)
BRANCHES = [
    (0x044, 0x04c41963, 0x096, '+0x18'),
    (0x0ae, 0x06c41263, 0x112, '+0x14'),
    (0x0ec, 0x12f61263, 0x210, '+0x10'),
    (0x238, 0x02c49763, 0x266, '+0x0c'),
]


def jal_x0(off):
    """J-type `jal x0, off` (off is a byte offset, even, +-1 MiB)."""
    assert off % 2 == 0 and -(1 << 20) <= off < (1 << 20)
    imm = off & 0x1fffff
    return (((imm >> 20) & 1) << 31 | ((imm >> 1) & 0x3ff) << 21 |
            ((imm >> 11) & 1) << 20 | ((imm >> 12) & 0xff) << 12 | 0x6f)


def bne_target(word):
    """Byte offset of a B-type branch."""
    imm = (((word >> 31) & 1) << 12 | ((word >> 7) & 1) << 11 |
           ((word >> 25) & 0x3f) << 5 | ((word >> 8) & 0xf) << 1)
    return imm - (1 << 13) if imm & (1 << 12) else imm


def main():
    elf, binf = sys.argv[1], sys.argv[2]
    nm = subprocess.run(['riscv64-unknown-elf-nm', elf], capture_output=True,
                        text=True, check=True).stdout
    addr = [int(l.split()[0], 16) for l in nm.splitlines() if l.endswith(' ' + FUNC)]
    if len(addr) != 1:
        sys.exit('%s: %s not found' % (elf, FUNC))
    base = addr[0] - LOAD
    img = bytearray(open(binf, 'rb').read())
    new = []
    for off, want, tgt, reg in BRANCHES:
        cur = struct.unpack_from('<I', img, base + off)[0]
        jal = jal_x0(tgt - off)
        if cur == jal:
            print('addrmap %s: already patched' % reg)
            continue
        if cur != want or bne_target(cur) != tgt - off:
            sys.exit('addrmap %s: %s+%#x is %08x, expected %08x -- not patching'
                     % (reg, FUNC, off, cur, want))
        new.append((base + off, jal, reg))
    for pos, jal, reg in new:
        struct.pack_into('<I', img, pos, jal)
        print('addrmap %s: LPDDR5 branch -> boot0 path (%08x at %#x)' % (reg, jal, LOAD + pos))
    open(binf, 'wb').write(img)


if __name__ == '__main__':
    main()
