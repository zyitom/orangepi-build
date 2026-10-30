#!/usr/bin/env python3
"""Bounded staged PM callback tests; console remains active; no firmware deep sleep."""
import argparse,pathlib,json,re,os,time,subprocess
P=pathlib.Path
ap=argparse.ArgumentParser();ap.add_argument('--level',choices=['freezer','devices','platform','processors','core'],default='freezer');ap.add_argument('--serial',action='store_true',help='add a separate experiment with async PM disabled');ap.add_argument('--output',required=True);a=ap.parse_args();d=P(a.output);d.mkdir(parents=True,exist_ok=False)
p=P('/sys/power/pm_test');old=re.search(r'\[([^]]+)\]',p.read_text())[1];assert old=='none'
settings={P('/sys/module/printk/parameters/console_suspend'):'N',P('/sys/power/pm_print_times'):'1',P('/sys/power/pm_debug_messages'):'1'}
if a.serial:settings[P('/sys/power/pm_async')]='0'
log=P('/proc/sys/kernel/printk');levels=log.read_text().split();settings[log]=' '.join(['8']+levels[1:])
original={str(q):q.read_text() for q in settings if q.exists()};assert '/sys/module/printk/parameters/console_suspend' in original and '/sys/power/pm_print_times' in original
(d/'original-controls.json').write_text(json.dumps(original,indent=2));(d/'boot-id.txt').write_text(P('/proc/sys/kernel/random/boot_id').read_text());(d/'dmesg-before.txt').write_bytes(subprocess.check_output(['dmesg']))
try:
 for q,v in settings.items():
  if q.exists():q.write_text(v)
 assert P('/sys/module/printk/parameters/console_suspend').read_text().strip() in ['N','0']
 p.write_text(a.level);assert '['+a.level+']' in p.read_text();os.sync()
 print(json.dumps({'phase':'pm_callback_debug','level':a.level,'serial_mode':a.serial,'console_kept_active':True,'callback_start_end_logging':True,'firmware_deep_sleep_exercised':False}),flush=True)
 start=time.monotonic();P('/sys/power/state').write_text('mem');elapsed=time.monotonic()-start
 (d/'returned.json').write_text(json.dumps({'elapsed_seconds':elapsed,'returned_from_state_write':True,'hardware_and_pm_result_requires_log_review':True},indent=2));print('PM_STATE_WRITE_RETURNED',elapsed,flush=True)
finally:
 p.write_text(old)
 for q,v in original.items():P(q).write_text(v)
 (d/'dmesg-after.txt').write_bytes(subprocess.check_output(['dmesg']))
