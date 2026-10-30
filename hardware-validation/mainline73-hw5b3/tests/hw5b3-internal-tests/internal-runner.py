#!/usr/bin/env python3
import pathlib,subprocess,json,os,signal,time,re,traceback
D=pathlib.Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-hw5b3-internal');D.mkdir(exist_ok=True,parents=True);P=pathlib.Path('/home/orangepi/all-drivers-tests/resume-current-model-20261029-121920-hw5b3-internal')
boot=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip();before=subprocess.check_output(['dmesg'],text=True);(D/'dmesg-before.txt').write_text(before);last=max([float(x) for x in re.findall(r'^\[\s*([0-9.]+)\]',before,re.M)],default=0)
caps={str(p):p.read_text() for p in pathlib.Path('/sys/devices/system/cpu/cpufreq').glob('policy*/scaling_max_freq')};trips={str(p):p.read_text() for p in pathlib.Path('/sys/class/thermal').glob('thermal_zone*/trip_point_*_temp')};rows=[]
def run(name,args,limit=120):
 print('START',name,flush=True);start=time.monotonic()
 with (D/(name+'.log')).open('w') as f:
  p=subprocess.Popen(args,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)
  try:r=p.wait(timeout=limit)
  except subprocess.TimeoutExpired:
   os.killpg(p.pid,signal.SIGTERM)
   try:p.wait(timeout=5)
   except subprocess.TimeoutExpired:os.killpg(p.pid,signal.SIGKILL);p.wait()
   r=124
 rows.append({'test':name,'returncode':r,'elapsed_seconds':round(time.monotonic()-start,3),'result':'PASS' if r==0 else 'INCOMPLETE_TIMEOUT' if r==124 else 'FAIL'});(D/'progress.json').write_text(json.dumps({'boot_id':boot,'tests':rows},indent=2)+'\n');print(json.dumps(rows[-1]),flush=True)
 new=subprocess.check_output(['dmesg'],text=True);added='\n'.join(l for l in new.splitlines() if (m:=re.match(r'^\[\s*([0-9.]+)\]',l)) and float(m[1])>last)
 if re.search(r'Oops:|\bBUG:|WARNING:|Page fault|IOMMU.*\bfault\b|synchronous external abort|blocked for more than',added,re.I):raise RuntimeError('new kernel fault, stop further test work')
try:
 run('inventory',['python3',str(P/'hardware-inventory.py')])
 run('internal-smoke',['python3',str(P/'internal-smoke.py')])
 run('power',['python3',str(P/'power-control-test.py'),str(D/'power')])
 run('pmu',['env','PMU_TEST_OUTPUT_DIR='+str(D/'pmu'),'python3',str(P/'pmu-test.py')])
 run('can-classic',['bash',str(P/'can-classic.sh')])
 run('can-fd',['bash',str(P/'canfd-test-final.sh')])
 run('dma',['bash',str(P/'dma-test.sh')],100)
 run('storage',['python3',str(P/'storage-direct-test.py'),str(D/'storage')],120)
 run('memory',['taskset','-c','4','memtester','1024M','1'],600)
except BaseException:
 (D/'exception.txt').write_text(traceback.format_exc());raise
finally:
 for n,v in caps.items():
  if pathlib.Path(n).read_text()!=v:pathlib.Path(n).write_text(v)
 after=subprocess.check_output(['dmesg'],text=True);(D/'dmesg-after.txt').write_text(after)
 changed={n:pathlib.Path(n).read_text() for n,v in {**caps,**trips}.items() if pathlib.Path(n).read_text()!=v}
 r={'result':'PASS' if len(rows)==9 and all(x['result']=='PASS' for x in rows) and not changed else 'FAIL','boot_id':boot,'tests':rows,'controls_unchanged':not changed,'changed_controls':changed,'kernel_taint':pathlib.Path('/proc/sys/kernel/tainted').read_text().strip()};(D/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
raise SystemExit(0 if r['result']=='PASS' else 1)
