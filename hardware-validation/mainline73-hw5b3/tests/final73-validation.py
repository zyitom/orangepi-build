from pathlib import Path
import subprocess,json,os,hashlib,time,re
P=Path;D=P('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-final73');D.mkdir(exist_ok=False)
assert os.uname().release=='7.3.0-hw5b' and os.uname().version=='#3 SMP PREEMPT_RT Thu Oct 29 12:27:57 CST 2026';boot=P('/proc/sys/kernel/random/boot_id').read_text().strip();assert boot!='4638c0d3-9905-4e8f-8002-ab2050aee925'
subprocess.run(['/usr/local/lib/rk3588-hw5b3/matches.py'],check=True)
assert subprocess.check_output(['systemctl','is-active','rk3588-hw5b3.service'],text=True).strip()=='active'
assert subprocess.run(['systemctl','is-enabled','rk3588-hw5b3-trial.timer'],capture_output=True,text=True).stdout.strip()=='disabled'
mods={}
for module in ['rknpu','rga3','rk_vcodec','rk_crypto2','rockchip_vdec7']:
 f=P(subprocess.check_output(['modinfo','-n',module],text=True).strip());src=subprocess.check_output(['modinfo','-F','srcversion',module],text=True).strip();assert (P('/sys/module')/module/'srcversion').read_text().strip()==src;mods[module]={'file':str(f),'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'srcversion':src}
rows=[];env=os.environ.copy();env['CRYPTO_TEST_OUTPUT_DIR']=str(D/'crypto')
for name,args in [('numerical-smoke',['python3','/home/orangepi/all-drivers-tests/final73-baseline.py']),('crypto',['python3','/home/orangepi/all-drivers-tests/crypto73-kernel-test.py']),('audio',['python3','/home/orangepi/all-drivers-tests/es8388-zero-playback.py','--output',str(D/'audio')]),('rtc',['python3','/home/orangepi/all-drivers-tests/rtc-real-alarm-events.py','--output',str(D/'rtc'),'--rounds','1'])]:
 print('FINAL_START',name,flush=True)
 with (D/(name+'.log')).open('w') as f:r=subprocess.run(args,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=100)
 rows.append({'check':name,'rc':r.returncode});print(json.dumps(rows[-1]),flush=True);assert r.returncode==0,name
 time.sleep(.2)
time.sleep(3.4);states={n:(P('/sys/bus/platform/devices')/n/'power/runtime_status').read_text().strip() for n in ['fdab0000.npu','fdab9000.iommu']};assert set(states.values())=={'suspended'},states
assert P('/proc/sys/kernel/tainted').read_text().strip()=='4096' and '[none]' in P('/sys/power/pm_test').read_text()
log=subprocess.check_output(['dmesg'],text=True);(D/'dmesg.txt').write_text(log);assert not re.search(r'Oops:|\bBUG:|WARNING:|Page fault|job timeout|synchronous external abort',log,re.I)
caps={p.name:{n:(p/n).read_text().strip() for n in ['scaling_min_freq','scaling_max_freq','scaling_governor']} for p in P('/sys/devices/system/cpu/cpufreq').glob('policy*')};assert [caps['policy'+str(i)]['scaling_max_freq'] for i in [0,4,6]]==['1800000','1200000','1200000']
r={'result':'PASS','boot_id':boot,'kernel_release':os.uname().release,'uts_version':os.uname().version,'module_identities':mods,'service':'active','trial_timer':'disabled','taint':4096,'checks':rows,'idle_runtime_states':states,'cpu_controls':caps,'pm_test':'none','firmware_log':[l for l in log.splitlines() if 'CSF FW' in l],'new_kernel_faults':False};(D/'result.json').write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True)
