#!/usr/bin/env python3
"""Verify three real minute alarms, hardware IRQ and RTC character events."""
import argparse
import datetime
import json
import os
from pathlib import Path
import select
import subprocess
import time

ap = argparse.ArgumentParser()
ap.add_argument('--output', required=True)
ap.add_argument('--rounds', type=int, default=3)
args = ap.parse_args()
d = Path(args.output)
d.mkdir(parents=True, exist_ok=False)
assert Path('/sys/bus/i2c/devices/6-0051/driver').resolve().name == 'rtc-hym8563'
rtcs = list(Path('/sys/bus/i2c/devices/6-0051/rtc').glob('rtc*'))
assert len(rtcs) == 1
rtc = Path('/sys/class/rtc') / rtcs[0].name
alarm = rtc / 'wakealarm'
assert not alarm.read_text().strip(), 'Existing alarm must not be overwritten'
assert abs(int((rtc / 'since_epoch').read_text()) - time.time()) < 4

def irqs():
    rows = [line for line in Path('/proc/interrupts').read_text().splitlines() if 'hym8563' in line]
    assert len(rows) == 1, rows
    return sum(map(int, rows[0].split(':', 1)[1].split()[:os.cpu_count()]))

fd = os.open('/dev/' + rtc.name, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
rows = []
(d / 'dmesg-before.txt').write_bytes(subprocess.check_output(['dmesg']))
try:
    for index in range(args.rounds):
        before = irqs()
        rtc_before = int((rtc / 'since_epoch').read_text())
        target = (rtc_before // 60 + 1) * 60
        # Avoid programming too close to the minute boundary.
        if target - rtc_before < 5:
            target += 60
        alarm.write_text(str(target))
        actual = int(alarm.read_text())
        assert actual == target
        deadline = time.monotonic() + actual - rtc_before + 12
        event = None
        print(json.dumps({'round': index, 'target_utc': datetime.datetime.fromtimestamp(actual, datetime.timezone.utc).isoformat(), 'irq_before': before}), flush=True)
        while time.monotonic() < deadline:
            if select.select([fd], [], [], min(2, max(0, deadline - time.monotonic())))[0]:
                event = int.from_bytes(os.read(fd, 8), 'little')
                break
        after = irqs()
        rtc_after = int((rtc / 'since_epoch').read_text())
        row = {'round': index, 'target_epoch': actual, 'rtc_after': rtc_after,
               'irq_before': before, 'irq_after': after, 'rtc_event': event,
               'alarm_irq_and_event': bool(event and event & 0xa0 == 0xa0 and after > before),
               'event_at_correct_minute': actual <= rtc_after <= actual + 3}
        rows.append(row)
        (d / 'rounds.json').write_text(json.dumps(rows, indent=2) + '\n')
        print(json.dumps(row), flush=True)
        assert row['alarm_irq_and_event'] and row['event_at_correct_minute'], row
        alarm.write_text('0')
    result = {'result': 'PASS', 'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
              'kernel_version': os.uname().version, 'rounds': rows,
              'clock_set_during_test': False, 'fake_irq_injected': False,
              'system_suspend_attempted': False, 'scope': 'awake hardware alarm and RTC core/user event; no battery/deep-wake claim'}
    (d / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result), flush=True)
finally:
    alarm.write_text('0')
    os.close(fd)
    (d / 'dmesg-after.txt').write_bytes(subprocess.check_output(['dmesg']))
