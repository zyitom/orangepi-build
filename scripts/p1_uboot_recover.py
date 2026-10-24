#!/usr/bin/env python3
"""P1 recovery watcher v3: wait for the board to power-cycle, grab the u-boot
prompt (spamming CTRL+C during autoboot), then boot the 6.12 kernel manually
with earlycon + loglevel=7 so the early hang becomes visible.

Run: python3 scripts/p1_uboot_recover.py [612|61]
     (then power-cycle the board; keep this running until it reports)

v3: the CH340 on this rig is powered from the board — every power-cycle
bounces /dev/ttyUSB0 (this killed two watchers via SerialException inside
wait_prompt, which v2 did not guard). ALL serial I/O including the catch and
boot attempt is now inside the reconnect guard, and on every fresh
(re)connect we chase the prompt for 15 s directly, so the ~1 s autoboot
window cannot be missed due to main-loop drain latency or a port bounce.
All raw bytes are teed to output/boot612-earlycon.events.

Logs: output/boot612-earlycon.log.<n> (attempt) + .<n>.summary + .events.
"""
import sys, os, time, serial

PORT = '/dev/ttyUSB0'
BAUD = 1500000
ROOTDIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTBASE = os.path.join(ROOTDIR, 'output', 'boot612-earlycon')
WHICH = (sys.argv[1] if len(sys.argv) > 1 else '612').strip()

V61 = '6.1.99-rt36-rockchip-rk3588'
BOOTARGS_T = ('root=UUID=dfc3fd05-53e0-4724-acd2-4dfebce826f3 rootwait '
              'rootfstype=ext4 console=ttyS2,1500000 console=tty1 consoleblank=0 '
              'loglevel=7 ubootpart=0b76f283-01 cma=128M '
              'isolcpus=domain,managed_irq,4-7 rcu_nocbs=4-7 rcu_nocb_poll '
              'irqaffinity=0-3 cgroup_enable=cpuset cgroup_memory=1 '
              'cgroup_enable=memory swapaccount=1 {earlycon}')

def files_for(which, fdtfile):
    """(Image path, dtb path, uInitrd path, earlycon args) relative to prefix."""
    if which == '61':
        return ('vmlinuz-%s' % V61, 'dtb-%s/%s' % (V61, fdtfile),
                'uInitrd-%s' % V61, '')
    return ('Image', 'dtb/%s' % fdtfile, 'uInitrd',
            'earlycon=uart8250,mmio32,0xfeb50000')

def drain(s, seconds):
    buf = b''
    t0 = time.time()
    while time.time() - t0 < seconds:
        d = s.read(8192)
        if d:
            buf += d
    return buf

def wait_prompt(s, total=120):
    """Continuous CTRL+C spam; True when a u-boot prompt appears. The autoboot
    window is ~1 s, so spamming must be continuous, never reactive."""
    t0 = time.time()
    last = b''
    while time.time() - t0 < total:
        s.write(b'\x03')
        d = drain(s, 0.12)
        if d:
            last += d
            if len(last) > 20000:
                last = last[-8000:]
            if last.rstrip().endswith(b'>') or last.rstrip().endswith(b':'):
                drain(s, 1.0)
                return True
            if b'Starting kernel' in last:
                return False  # missed; caller waits for next reset
    return False

def cmd(s, c, wait=2.0):
    s.write((c + '\n').encode())
    return drain(s, wait)

def parse_env(out):
    env = {}
    for line in out.decode(errors='replace').splitlines():
        if line.startswith('##') or '=' not in line:
            continue
        k, v = line.split('=', 1)
        env.setdefault(k.strip(), v.strip())
    return env

def find_bootfs(s, want_file):
    """Return (devtype, devnum, prefix) whose listing shows want_file."""
    for devnum in ('0', '1'):
        for prefix in ('/boot/', '/'):
            out = cmd(s, 'ls mmc %s:1 %s' % (devnum, prefix), 3)
            txt = out.decode(errors='replace')
            if want_file in txt or 'uInitrd' in txt:
                return 'mmc', devnum, prefix
    return None, None, None

def listing_ok(s, devtype, devnum, prefix):
    txt = cmd(s, 'ls %s %s:1 %s' % (devtype, devnum, prefix), 3)
    return 'uInitrd' in txt.decode(errors='replace')

def attempt(s, n):
    logf = open('%s.log.%d' % (OUTBASE, n), 'wb', buffering=0)
    print('caught u-boot prompt; probing env...')
    env = parse_env(cmd(s, 'printenv devtype devnum prefix fdtfile '
                          'kernel_addr_r ramdisk_addr_r fdt_addr_r', 3))
    fdtfile = env.get('fdtfile') or 'rockchip/rk3588s-orangepi-5.dtb'
    ka = env.get('kernel_addr_r') or '0x00280000'
    ra = env.get('ramdisk_addr_r') or '0x0a200000'
    fa = env.get('fdt_addr_r') or '0x0a100000'
    img, dtb, ird, ec = files_for(WHICH, fdtfile)
    bootargs = BOOTARGS_T.format(earlycon=ec)

    devtype = env.get('devtype'); devnum = env.get('devnum')
    prefix = env.get('prefix')
    if prefix:
        prefix = '/' + prefix.lstrip('/')
        if not prefix.endswith('/'):
            prefix += '/'
    if not devtype or not devnum or not prefix or \
       not listing_ok(s, devtype, devnum, prefix):
        devtype, devnum, prefix = find_bootfs(s, img)
    if not devtype:
        print('NO boot filesystem found (ls mmc 0:1 / 1:1 both failed)')
        return False
    print('bootfs: %s %s:%s prefix=%s' % (WHICH, devtype, devnum, prefix))
    print('addrs: kernel=%s ramdisk=%s fdt=%s fdtfile=%s' % (ka, ra, fa, fdtfile))

    steps = [
        ('setenv bootargs "%s"' % bootargs, None),
        ('load %s %s:1 %s %s%s' % (devtype, devnum, ra, prefix, ird), ird),
        ('load %s %s:1 %s %s%s' % (devtype, devnum, ka, prefix, img), img),
        ('load %s %s:1 %s %s%s' % (devtype, devnum, fa, prefix, dtb), dtb),
        ('fdt addr %s' % fa, None),
        ('fdt resize 65536', None),
        ('echo BOOTING_NOW', None),
    ]
    for c, expect in steps:
        out = cmd(s, c, 8)
        txt = out.decode(errors='replace')
        logf.write(out)
        print('  %s => %s' % (c[:60], txt.strip().splitlines()[-1][:100]
                              if txt.strip() else '(no output)'))
        if expect is not None and 'bytes read' not in txt \
           and 'bytes moved' not in txt:
            print('LOAD FAILED: %s — NOT booting, re-arm for next reset' % c)
            logf.close()
            return False
    s.write(('booti %s %s %s\n' % (ka, ra, fa)).encode())
    print('booti sent (%s); capturing kernel output (300 s)...' % WHICH)
    got = drain(s, 300)
    logf.write(got)
    logf.close()
    text = got.replace(b'\r', b'').decode(errors='replace')
    lines = [l for l in text.splitlines() if l.strip()]
    markers = {m: text.count(m) for m in
               ('Starting kernel', 'Booting Linux', 'earlycon', 'Linux version',
                'Kernel panic', 'login:', 'Run /sbin/init', 'CPU features')}
    print('markers: %s' % {k: v for k, v in markers.items() if v})
    print('--- kernel output: %d non-blank lines, last 60 ---' % len(lines))
    print('\n'.join(lines[-60:]))
    open('%s.log.%d.summary' % (OUTBASE, n), 'w').write(text)
    return True

def lose(s, why):
    print('serial lost (%s); reconnecting...' % why)
    try:
        s.close()
    except Exception:
        pass
    return None

def main():
    print('watcher v3 (%s): waiting for board reset / u-boot (6 h); '
          'power-cycle the board now...' % WHICH)
    evf = open(OUTBASE + '.events', 'ab', buffering=0)
    t0 = time.time()
    n = 0
    s = None
    fresh = True  # chase the prompt right after every (re)connect
    while time.time() - t0 < 21600:
        try:
            if s is None:
                s = serial.Serial(PORT, BAUD, timeout=0.2)
                fresh = True
            if fresh:
                fresh = False
                if wait_prompt(s, total=15):
                    n += 1
                    if attempt(s, n):
                        return 0
                    print('attempt %d incomplete; re-armed for next reset' % n)
                continue
            d = drain(s, 1.0)
            if not d:
                continue
            evf.write(d)
            if any(w in d for w in (b'Hit key', b'U-Boot', b'boot', b'DDR')):
                if wait_prompt(s):
                    n += 1
                    if attempt(s, n):
                        return 0
                    print('attempt %d incomplete; re-armed for next reset' % n)
        except serial.SerialException as e:
            s = lose(s, repr(e))
            time.sleep(2)
        except OSError as e:
            s = lose(s, repr(e))
            time.sleep(2)
    print('no u-boot prompt caught in 6 h (board powered?)')
    return 3

if __name__ == '__main__':
    sys.exit(main())
