#!/usr/bin/env python3
"""Minimal serial console driver for the OPI5 board (1500000 8N1, /dev/ttyUSB0).

Used by the mainline-6.12 migration work for read-only board inspection and
text-only file pushes. Never sends raw binary over the FIQ/8250 console.
"""
import re
import serial
import sys
import time

PORT = '/dev/ttyUSB0'
BAUD = 1500000
ANSI_RE = re.compile(rb'\x1b\[[0-9;?]*[a-zA-Z]')


class Board:
    def __init__(self, port=PORT, baud=BAUD):
        self.ser = serial.Serial(port, baud, timeout=0.2)
        self.n = 0
        self.ser.reset_input_buffer()

    def close(self):
        try:
            self.ser.close()
        except Exception:
            pass

    def drain(self, t):
        end = time.time() + t
        buf = b''
        while time.time() < end:
            d = self.ser.read(8192)
            if d:
                buf += d
        return buf

    def _clean(self, buf):
        return ANSI_RE.sub(b'', buf.replace(b'\r', b'')).decode('utf-8', 'replace')

    def alive(self):
        self.ser.write(b'\r\n')
        buf = self.drain(2.0)
        txt = self._clean(buf)
        if 'login:' in txt:
            return 'login'
        if 'orangepi@' in txt or txt.rstrip().endswith(('$', '#')):
            return 'shell'
        return None

    def login(self):
        self.ser.write(b'orangepi\n')
        buf = self.drain(1.5)
        if b'assword' in buf:
            self.ser.write(b'orangepi\n')
            self.drain(2.0)

    def connect(self):
        # clear any half-typed line / PS2 continuation left by a dropped char
        self.ser.write(b'\x03')
        time.sleep(0.3)
        self.ser.write(b'\n')
        self.drain(0.3)
        for _ in range(3):
            st = self.alive()
            if st == 'login':
                self.login()
                st = self.alive()
            if st == 'shell':
                return st
            time.sleep(0.5)
        return None

    def run(self, cmd, timeout=30, idle=1.5):
        """Run cmd, return (rc:int|None, output:str). Text-mode only.

        The FIQ console corrupts lines much past ~70 chars, so the command and
        the status marker go out as two short lines. The marker echo
        ('echo __M7__$?') can never match the expanded output ('__M7__0').
        """
        self.n += 1
        n = self.n
        self.ser.reset_input_buffer()
        self.ser.write(cmd.encode() + b'\n')
        time.sleep(0.05)
        self.ser.write(('echo __M%d__$?\n' % n).encode())
        buf = b''
        marker = '__M%d__' % n
        end = time.time() + timeout
        while time.time() < end:
            d = self.ser.read(8192)
            if d:
                buf += d
                end = time.time() + idle
        txt = self._clean(buf)
        m = re.search(r'\n' + re.escape(marker) + r'(\d+)\r?\n', txt)
        if not m:
            return None, txt
        rc = int(m.group(1))
        out = txt[:m.start()]
        # drop the trailing marker-command echo, if it landed inside the output
        out = re.sub(r'\n?echo __M%d__\$?\?\s*$' % n, '', out)
        return rc, out.strip('\n')

    def run_checked(self, cmd, timeout=30, tries=3):
        rc, out = None, ''
        for _ in range(tries):
            rc, out = self.run(cmd, timeout)
            if rc is not None:
                return rc, out
        return rc, out

    def sudo(self, cmd, timeout=60, idle=1.5):
        return self.run("echo orangepi | sudo -S sh -c %s" % shquote(cmd), timeout, idle)

    def push_text(self, local, remote, timeout=10):
        """Push a small text file as base64 lines; returns True on md5 match."""
        import base64
        import hashlib
        data = open(local, 'rb').read()
        want = hashlib.md5(data).hexdigest()
        b64 = base64.b64encode(data).decode()
        self.run('rm -f %s.b64 %s' % (remote, remote), 10)
        for i in range(0, len(b64), 55):
            self.ser.write(('echo %s >>%s.b64\n' % (b64[i:i+55], remote)).encode())
            time.sleep(0.12)
        time.sleep(0.3)
        self.run('base64 -d %s.b64 >%s && rm -f %s.b64' % (remote, remote, remote), 15)
        rc, out = self.run('md5sum %s' % remote, 15)
        return want in out


def shquote(s):
    return "'" + s.replace("'", "'\\''") + "'"


def main():
    b = Board()
    try:
        st = b.connect()
        print('STATE:', st)
        if st is None:
            return 3
        cmd = ' '.join(sys.argv[1:]) or 'uname -r'
        rc, out = b.run(cmd, 60)
        print(out)
        print('RC=%s' % rc)
        return 0 if rc == 0 else 1
    finally:
        b.close()


if __name__ == '__main__':
    sys.exit(main())
