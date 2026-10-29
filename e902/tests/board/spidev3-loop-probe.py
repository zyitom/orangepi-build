#!/usr/bin/env python3
"""SPI3 SCLK(PE1,pin23) -> MISO(PE3,pin21) wire discriminator via spidev.
With the 21<->23 loop wire, SCLK edges are looped onto MISO, so a full-duplex
transfer at mode 0 should return a UNIFORM byte pattern (MISO samples SCLK just
after the rising edge -> 0xFF). A floating/open wire returns mixed bits.
Software-only ioctl; no pinmux writes. Note: the BSP spi-ng declares a
controller minimum of 187.5kHz (SUNXI_SPI_MIN_FREQUENCY); lower rates are
rejected EINVAL by mainline __spi_validate. Usage: sudo python3
spidev3-loop-probe.py /dev/spidev3.0 [bytes] [hz=1000000]"""
import ctypes, fcntl, os, struct, sys

SPI_IOC_MAGIC = 0x6B
def _IOW(t, nr, size): return (1 << 30) | (size << 16) | (t << 8) | nr
class spi_ioc_transfer(ctypes.Structure):
    _fields_ = [("tx_buf", ctypes.c_uint64), ("rx_buf", ctypes.c_uint64),
                ("len", ctypes.c_uint32), ("speed_hz", ctypes.c_uint32),
                ("delay_usecs", ctypes.c_uint16), ("bits_per_word", ctypes.c_uint8),
                ("cs_change", ctypes.c_uint8), ("tx_nbits", ctypes.c_uint8),
                ("rx_nbits", ctypes.c_uint8), ("word_delay_usecs", ctypes.c_uint8),
                ("pad", ctypes.c_uint8)]
SPI_IOC_MESSAGE1 = _IOW(SPI_IOC_MAGIC, 0, ctypes.sizeof(spi_ioc_transfer))

def main():
    dev = sys.argv[1] if len(sys.argv) > 1 else "/dev/spidev3.0"
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 32
    hz = int(sys.argv[3]) if len(sys.argv) > 3 else 1000000
    fd = os.open(dev, os.O_RDWR)
    runs = []
    try:
        for k in range(3):
            tx = (ctypes.c_uint8 * n)(*([0xA5] * n))
            rx = (ctypes.c_uint8 * n)()
            t = spi_ioc_transfer()
            t.tx_buf = ctypes.addressof(tx)
            t.rx_buf = ctypes.addressof(rx)
            t.len = n
            t.speed_hz = hz
            t.bits_per_word = 8
            fcntl.ioctl(fd, SPI_IOC_MESSAGE1, t, True)
            rxb = bytes(rx)
            uniform = len(set(rxb)) == 1
            runs.append({"rx_hex": rxb.hex(), "uniform": uniform,
                         "distinct": len(set(rxb))})
            print("run %d: rx=%s uniform=%s" % (k, rxb.hex(), uniform))
    finally:
        os.close(fd)
    u = all(r["uniform"] for r in runs)
    print("SPI-LOOP-DISCRIMINATOR", "UNIFORM" if u else "MIXED",
          "(uniform => wire likely connected, SCLK drives; mixed => floating MISO)")
    return 0 if u else 1

if __name__ == "__main__":
    sys.exit(main())
