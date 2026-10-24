#!/usr/bin/env python3
"""Push one file to the board over the serial console via the rx2 windowed
protocol. Usage: push_deb_612.py <local> <board-path>

Reuses finish_install.py's Board (connect/console-reset/xfer machinery);
re-pushes the rx2 receiver if its md5 changed.
"""
import sys, os, hashlib
sys.path.insert(0, '/home/zyi/Desktop/orangepi5-build')
from finish_install import Board, log, RX2_LOCAL

def main():
    local, remote = sys.argv[1], sys.argv[2]
    b = Board()
    try:
        st = b.connect()
        if st is None:
            log('board not alive'); return 3
        if st == 'login':
            b.login()
        b.setup_console()

        want_rx = hashlib.md5(open(RX2_LOCAL, 'rb').read()).hexdigest()
        if b.md5('/tmp/rx2.py') != want_rx:
            log('pushing rx2.py receiver...')
            if not b.push_small(RX2_LOCAL, '/tmp/rx2.py'):
                log('FATAL: rx2 push failed'); return 2
            log('rx2.py ok')

        log('transferring %s -> %s (%.1f MB)' % (local, remote, os.path.getsize(local)/1e6))
        if not b.xfer(local, remote):
            log('FATAL: xfer failed'); return 4
        log('xfer ok, md5 verified board-side')
        return 0
    finally:
        b.close()

if __name__ == '__main__':
    sys.exit(main())
