from pathlib import Path
import subprocess,time,json,re,os
D=Path('/home/orangepi/all-drivers-results/pm-callbacks13');D.mkdir(exist_ok=True,parents=True)
p=Path('/sys/power/pm_test');original=re.search(r'\[([^]]+)\]',p.read_text())[1];assert original=='none';assert 'mem' in Path('/sys/power/state').read_text().split();assert Path('/proc/sys/kernel/tainted').read_text().strip()=='4096'
before=subprocess.check_output(['dmesg'],text=True);last=max(float(x) for x in re.findall(r'^\[\s*([0-9.]+)\]',before,re.M));(D/'dmesg-before.txt').write_text(before);rows=[]
try:
 for level in ['freezer','devices']:
  p.write_text(level);assert '['+level+']' in p.read_text();os.sync();start=time.monotonic();print('PM_TEST_START',level,flush=True)
  Path('/sys/power/state').write_text('mem');elapsed=time.monotonic()-start;assert elapsed>=4,(level,elapsed)
  after=subprocess.check_output(['dmesg'],text=True);added='\n'.join(l for l in after.splitlines() if (m:=re.match(r'^\[\s*([0-9.]+)\]',l)) and float(m[1])>last)
  assert not re.search(r'\bOops:|\bBUG:|WARNING:|external abort|Page fault|Some devices failed|failed to suspend|failed to resume|PM:.*error',added,re.I),added
  assert Path('/proc/sys/kernel/tainted').read_text().strip()=='4096'
  rows.append({'level':level,'result':'PASS','elapsed_seconds':elapsed});print(json.dumps(rows[-1]),flush=True)
finally:
 p.write_text(original);(D/'dmesg-after.txt').write_bytes(subprocess.check_output(['dmesg']))
r={'result':'PASS','boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'pm_test_restored':original,'tests':rows,'scope':'kernel freezer/device callback test with automatic test delay; not real firmware/deep retention or battery wake test'};(D/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
