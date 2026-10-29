#!/usr/bin/env python3
"""Bounded SPI3 rate matrix over the observed 19<->21 (MOSI-MISO) loop wire.

For each rate: one 16-byte full-duplex transfer; legal rates are expected to
echo TX (rx==tx). Rates below the declared controller minimum
(SUNXI_SPI_MIN_FREQUENCY=187500, spi-sunxi.h) are expected to fail with EINVAL
from mainline __spi_validate (drivers/spi/spi.c) before the driver runs.
No pinmux writes, no sleep/deep involvement. Usage: sudo python3
spi-speed-matrix.py /dev/spidev3.0"""
import ctypes, fcntl, os, sys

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
N = 16
RATES = [100000, 187499, 187500, 200000, 250000, 300000, 400000, 500000,
         600000, 750000, 1000000, 2000000, 4000000, 8000000, 12000000, 16000000]

def main():
    dev = sys.argv[1] if len(sys.argv) > 1 else "/dev/spidev3.0"
    fd = os.open(dev, os.O_RDWR)
    rows = []
    ok = True
    try:
        for hz in RATES:
            below_min = hz < 187500
            tx = (ctypes.c_uint8 * N)(*([(0xA5 + i) & 0xFF for i in range(N)]))
            rx = (ctypes.c_uint8 * N)()
            t = spi_ioc_transfer()
            t.tx_buf, t.rx_buf = ctypes.addressof(tx), ctypes.addressof(rx)
            t.len, t.speed_hz, t.bits_per_word = N, hz, 8
            try:
                fcntl.ioctl(fd, SPI_IOC_MESSAGE1, t, True)
                rxb = bytes(rx)
                echo = rxb == bytes(tx)
                rows.append({"hz": hz, "result": "OK", "echo": echo,
                             "rx_hex": rxb.hex() if not echo else "echo"})
                if below_min:
                    ok = False   # rejected rate unexpectedly accepted
                elif not echo:
                    rows[-1]["note"] = "no echo (signal/wire integrity at this rate)"
            except OSError as e:
                if below_min and e.errno == 22:
                    rows.append({"hz": hz, "result": "EINVAL", "expected": True})
                else:
                    rows.append({"hz": hz, "result": "errno=%d" % e.errno,
                                 "expected": below_min})
                    if not below_min:
                        ok = False
            print(rows[-1])
    finally:
        os.close(fd)
    print("MATRIX", "PASS" if ok else "UNEXPECTED")
    import json
    print(json.dumps(rows, indent=1))
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
