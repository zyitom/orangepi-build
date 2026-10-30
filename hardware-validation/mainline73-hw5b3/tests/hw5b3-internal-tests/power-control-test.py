#!/usr/bin/env python3
"""Bounded DVFS down-cap, idle/timer and real RTC/I2C reads; restore controls."""
import json
import multiprocessing
import os
import pathlib
import subprocess
import sys
import time

d = pathlib.Path(sys.argv[1])
d.mkdir(parents=True, exist_ok=True)
root = pathlib.Path('/sys/devices/system/cpu')
policies = sorted((root / 'cpufreq').glob('policy*'))
saved = {str(p): {n: (p / n).read_text().strip() for n in
                 ['scaling_governor', 'scaling_min_freq', 'scaling_max_freq']}
         for p in policies}
(d / 'controls-before.json').write_text(json.dumps(saved, indent=2) + '\n')
critical = {str(p): p.read_text() for p in pathlib.Path('/sys/class/thermal').glob('thermal_zone*/trip_point_0_temp')}

def irqs():
    result = {}
    for line in pathlib.Path('/proc/interrupts').read_text().splitlines():
        fields = line.split()
        if len(fields) >= 10 and fields[0].endswith(':') and all(x.isdecimal() for x in fields[1:9]):
            result[fields[-1]] = [int(x) for x in fields[1:9]]
    return result

def idle():
    return {str(p): int(p.read_text()) for p in root.glob('cpu[0-9]/cpuidle/state*/usage')}

def timer_worker(cpu):
    os.sched_setaffinity(0, {cpu})
    for _ in range(100):
        time.sleep(.02)

before_irq, before_idle = irqs(), idle()
workers = [multiprocessing.Process(target=timer_worker, args=(i,)) for i in range(8)]
for w in workers:
    w.start()
for w in workers:
    w.join(10)
    assert not w.is_alive() and w.exitcode == 0
after_irq, after_idle = irqs(), idle()
timer_delta = [b - a for a, b in zip(before_irq['arch_timer'], after_irq['arch_timer'])]
assert all(x > 0 for x in timer_delta), timer_delta
idle_delta = {p: after_idle[p] - n for p, n in before_idle.items()}
assert all(v >= 0 for v in idle_delta.values())
for cpu in range(8):
    assert sum(v for p, v in idle_delta.items() if f'/cpu{cpu}/' in p) > 0, cpu

# Restrict only the little cluster, never exceeding any existing maximum.
p = root / 'cpufreq/policy0'
control = p / 'scaling_max_freq'
original = saved[str(p)]['scaling_max_freq']
minimum = saved[str(p)]['scaling_min_freq']
samples = {}
try:
    for label, limit in [('minimum_cap', minimum), ('restored_cap', original)]:
        control.write_text(limit + '\n')
        with (d / (label + '-stress.log')).open('w') as f:
            stress = subprocess.Popen(['taskset', '-c', '0-3', 'stress-ng', '--cpu', '4',
                                       '--cpu-method', 'int64', '--verify', '--timeout', '3s'],
                                      stdout=f, stderr=subprocess.STDOUT)
            try:
                time.sleep(.6)
                samples[label] = [int((p / 'scaling_cur_freq').read_text())]
                for _ in range(4):
                    time.sleep(.2)
                    samples[label].append(int((p / 'scaling_cur_freq').read_text()))
                stress.wait(timeout=10)
                assert stress.returncode == 0
            finally:
                if stress.poll() is None:
                    stress.terminate()
                    stress.wait(timeout=5)
        assert all(v <= int(limit) for v in samples[label]), samples
    assert max(samples['minimum_cap']) <= int(minimum)
    assert max(samples['restored_cap']) > max(samples['minimum_cap']), samples
finally:
    control.write_text(original + '\n')
for path, values in saved.items():
    assert all((pathlib.Path(path) / name).read_text().strip() == value for name, value in values.items()), path
assert all(pathlib.Path(p).read_text() == value for p, value in critical.items())

# RTC reads call hym8563 on I2C6; no bus scan or register writes are used.
controller = (pathlib.Path('/sys/bus/i2c/devices/i2c-6').resolve().parent.name)
assert '6-0051' in str(pathlib.Path('/sys/class/rtc/rtc0/device').resolve())
first = irqs()
times = []
for _ in range(32):
    times.append(pathlib.Path('/sys/class/rtc/rtc0/time').read_text().strip())
last = irqs()
i2c_delta = sum(last[controller]) - sum(first[controller])
assert i2c_delta >= 32, (controller, i2c_delta)
result = {'result': 'PASS', 'dvfs_khz': samples, 'all_original_caps_governors_and_critical_trips_restored': True,
          'arch_timer_irq_delta_per_cpu': timer_delta, 'cpuidle_entry_deltas': idle_delta,
          'rtc_read_count': len(times), 'rtc_i2c_controller': controller, 'rtc_i2c_irq_delta': i2c_delta,
          'scope': 'existing OPP limits only, little-cluster down-cap and restore; idle/timer functionality, powered RTC/I2C reads; no system suspend, watchdog reset or battery-retention qualification'}
(d / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
