import pathlib,subprocess,json,time,re
P=pathlib.Path;D=P('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-pm73-staged');D.mkdir(exist_ok=False);rows=[]
for level in ['freezer','devices','platform','processors','core']:
 print('PM_START',level,flush=True);b=subprocess.check_output(['dmesg'],text=True)
 r=subprocess.run(['python3','/home/orangepi/all-drivers-tests/pm73-staged.py','--level',level,'--output',str(D/level)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=75);(D/(level+'.log')).write_text(r.stdout);print(r.stdout,flush=True)
 a=subprocess.check_output(['dmesg'],text=True);delta=a[len(b):] if a.startswith(b) else a;(D/(level+'-delta.txt')).write_text(delta)
 row={'level':level,'returncode':r.returncode,'result':'PASS' if r.returncode==0 else 'FAIL'};rows.append(row);(D/'progress.json').write_text(json.dumps(rows,indent=2));print(json.dumps(row),flush=True)
 assert r.returncode==0 and P('/proc/sys/kernel/tainted').read_text().strip()=='4096'
 assert not re.search(r'Oops:|\bBUG:|WARNING:|synchronous external abort|PM:.*failed|returned -[1-9]',delta,re.I),delta[-4000:]
 assert '[none]' in P('/sys/power/pm_test').read_text()
(D/'result.json').write_text(json.dumps(dict(result='PASS',boot_id=P('/proc/sys/kernel/random/boot_id').read_text().strip(),levels=rows,actual_firmware_deep_sleep=False),indent=2))
