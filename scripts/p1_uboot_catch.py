#!/usr/bin/env python3
"""Catch u-boot after a SysRq-b warm reboot, then hold a read-only console log.

Flow: send BREAK+'b' (reboot) -> CH340 drops/re-enumerates (board-powered) ->
reopen loop, spam spaces to stop autoboot -> once caught ('Hit any key'/prompt),
stop writing and become a pure read-logger. If autoboot escapes us ('Booting
Linux' seen), wait for the kernel to settle back into its initramfs-wait wedge
and re-send BREAK+b (max 5 attempts).

Raw bytes append to output/boot9-uboot-catch.log. Commands are sent by a
separate write-only opener (scripts/serial_send.py); this script never writes
after the prompt is caught.
"""
import serial
import sys
import time

PORT = '/dev/ttyUSB0'
BAUD = 1500000
LOG = '/home/zyi/Desktop/orangepi5-build/output/boot9-uboot-catch.log'
MAX_ATTEMPTS = 5


def log(msg):
    sys.stderr.write('[catch %s] %s\n' % (time.strftime('%H:%M:%S'), msg))
    sys.stderr.flush()


def open_port():
    try:
        return serial.Serial(PORT, BAUD, timeout=0.05)
    except Exception:
        return None


def send_reboot(s):
    try:
        s.sendBreak(0.4)
        time.sleep(0.3)
        s.write(b'b')
        s.flush()
        return True
    except Exception as e:
        log('reboot send failed: %r' % e)
        return False


def main():
    f = open(LOG, 'ab', 0)
    f.write(b'\n===== CATCH START %s =====\n' % time.strftime('%F %T').encode())

    s = open_port()
    attempt = 0
    if s:
        attempt = 1
        send_reboot(s)
        log('reboot sent (attempt 1)')
        try:
            s.close()
        except Exception:
            pass

    caught = False
    seen_uboot = False
    seen_linux = False
    reboot_deadline = time.time() + 60
    last_spam = 0.0

    while True:
        if s is None:
            s = open_port()
            if s is None:
                time.sleep(0.03)
                continue
        try:
            d = s.read(8192)
            if d:
                f.write(d)
                low = d.lower()
                if not caught:
                    if b'hit any key' in low or b'stop autoboot' in low.replace(b':', b' '):
                        caught = True
                        log('AUTOBOOT PROMPT SEEN - stopping spam')
                        s.write(b' ')
                        s.flush()
                    elif b'u-boot' in low and b'booting' not in low[:20]:
                        seen_uboot = True
                    if b'opi#' in d or d.rstrip().endswith(b'#') or b'=>' == d.strip()[-2:]:
                        caught = True
                        log('SHELL PROMPT SEEN')
                    if b'booting linux on physical' in low:
                        seen_linux = True
                        log('missed autoboot - kernel booting, will retry')
            # spam to stop autoboot while not caught
            if not caught and seen_uboot and time.time() - last_spam > 0.05:
                try:
                    s.write(b' ')
                    s.flush()
                except Exception:
                    pass
                last_spam = time.time()
            # retry logic
            if not caught:
                now = time.time()
                if seen_linux and now > reboot_deadline - 30:
                    if attempt < MAX_ATTEMPTS:
                        attempt += 1
                        seen_linux = False
                        seen_uboot = False
                        send_reboot(s)
                        reboot_deadline = now + 60
                        log('retry: reboot sent (attempt %d)' % attempt)
                elif now > reboot_deadline:
                    if attempt < MAX_ATTEMPTS:
                        attempt += 1
                        send_reboot(s)
                        reboot_deadline = now + 60
                        log('timeout: reboot resent (attempt %d)' % attempt)
                    else:
                        log('giving up on catching after %d attempts' % attempt)
                        time.sleep(5)
        except Exception as e:
            log('port error %r - reopening' % e)
            try:
                s.close()
            except Exception:
                pass
            s = None
            time.sleep(0.03)


if __name__ == '__main__':
    main()
