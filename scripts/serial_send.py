#!/usr/bin/env python3
"""Write-only serial sender (does not read; the catch logger owns reads).
Usage: serial_send.py 'text to send'   (no trailing newline added)
       serial_send.py -b <char>        (BREAK then char, e.g. sysrq)
"""
import serial
import sys
import time

PORT = '/dev/ttyUSB0'
BAUD = 1500000


def main():
    args = sys.argv[1:]
    s = serial.Serial(PORT, BAUD, timeout=0.1)
    try:
        if args and args[0] == '-b':
            s.sendBreak(0.4)
            time.sleep(0.3)
            s.write(args[1].encode())
        else:
            s.write(' '.join(args).encode())
        s.flush()
        time.sleep(0.2)
    finally:
        s.close()


if __name__ == '__main__':
    main()
