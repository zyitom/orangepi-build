#!/usr/bin/env python3
"""Exercise the onboard output DMA with zeros; never open a capture stream."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

ap = argparse.ArgumentParser()
ap.add_argument('--output', required=True)
args = ap.parse_args()
d = Path(args.output)
d.mkdir(parents=True, exist_ok=False)
assert Path('/sys/bus/i2c/devices/6-0010/driver').resolve().name == 'es8328'
cards = Path('/proc/asound/cards').read_text()
(d / 'cards.txt').write_text(cards)
match = re.search(r'^\s*(\d+) \[rockchipes8388\s*\]', cards, re.M)
assert match, cards
card = match[1]
pcm = Path('/proc/asound/card' + card + '/pcm0p/sub0')
assert pcm.is_dir()

def irqs():
    rows = {}
    for line in Path('/proc/interrupts').read_text().splitlines():
        fields = line.split()
        if len(fields) > os.cpu_count() + 2 and fields[0].endswith(':') and all(x.isdecimal() for x in fields[1:os.cpu_count()+1]):
            rows[' '.join(fields[os.cpu_count()+1:])] = sum(map(int, fields[1:os.cpu_count()+1]))
    return rows

before = irqs()
started = time.monotonic()
samples = []
(d / 'dmesg-before.txt').write_bytes(subprocess.check_output(['dmesg']))
with (d / 'aplay.log').open('w') as log:
    p = subprocess.Popen(['aplay', '-v', '--dump-hw-params', '-D', 'hw:' + card + ',0',
                          '-t', 'raw', '-f', 'S16_LE', '-c', '2', '-r', '48000',
                          '-d', '3', '/dev/zero'], stdout=log, stderr=subprocess.STDOUT)
    try:
        while p.poll() is None and time.monotonic() - started < 12:
            samples.append({'elapsed_seconds': time.monotonic() - started,
                            'status': (pcm / 'status').read_text(),
                            'hw_params': (pcm / 'hw_params').read_text(),
                            'i2s_runtime': Path('/sys/bus/platform/devices/fe480000.i2s/power/runtime_status').read_text().strip(),
                            'clocks': [line.strip() for line in Path('/sys/kernel/debug/clk/clk_summary').read_text().splitlines() if 'i2s1_8ch' in line]})
            time.sleep(.15)
        rc = p.wait(timeout=2)
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait(timeout=5)
elapsed = time.monotonic() - started
after = irqs()
delta = {name: after[name] - value for name, value in before.items() if name in after and after[name] > value}
(d / 'samples.json').write_text(json.dumps(samples, indent=2) + '\n')
(d / 'irq-delta.json').write_text(json.dumps(delta, indent=2) + '\n')
log = (d / 'aplay.log').read_text()
running = [row for row in samples if 'state: RUNNING' in row['status']]
assert rc == 0 and len(running) >= 3, (rc, log, len(running))
assert all(row['i2s_runtime'] == 'active' and 'rate: 48000' in row['hw_params'] and 'channels: 2' in row['hw_params'] and 'format: S16_LE' in row['hw_params'] for row in running)
hw_ptr = [int(m[1]) for row in running if (m := re.search(r'hw_ptr\s*:\s*(\d+)', row['status']))]
assert len(hw_ptr) >= 2 and max(hw_ptr) - min(hw_ptr) >= 48000, hw_ptr
assert 2.7 <= elapsed < 8 and not re.search(r'underrun|xrun|write error|Input/output error', log, re.I), (elapsed, log)
dma_irq = {name: value for name, value in delta.items() if 'dma' in name.lower()}
assert dma_irq, delta
assert any('i2s1_8ch_mclkout' in line and '12288000' in line for row in running for line in row['clocks']), running[0]['clocks']
result = {'result': 'PASS', 'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip(),
          'pcm': 'hw:' + card + ',0', 'format': 'S16_LE', 'rate': 48000, 'channels': 2,
          'elapsed_seconds': elapsed, 'running_samples': len(running), 'hw_ptr_frames': hw_ptr,
          'dma_irq_delta': dma_irq, 'input': '/dev/zero', 'capture_opened': False,
          'scope': 'I2C codec probe, I2S1 clock and playback DMA progress only; no analog signal or microphone quality claim'}
(d / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
(d / 'dmesg-after.txt').write_bytes(subprocess.check_output(['dmesg']))
print(json.dumps(result), flush=True)
