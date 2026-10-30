#!/usr/bin/env python3
"""Bounded GPU context churn with owned trace instance and no RGA submissions."""
import concurrent.futures,json,os,pathlib,re,signal,subprocess,threading,time,traceback
P=pathlib.Path('/home/orangepi/hw-verify-20261027');D=pathlib.Path(os.environ['GPU_CHURN_OUTPUT']);D.mkdir(parents=True,exist_ok=False)
seconds=int(os.environ.get('GPU_CHURN_SECONDS','300'));assert 30<=seconds<=1200
T=pathlib.Path('/sys/kernel/tracing/instances/hw4_gpu_churn');assert not T.exists();T.mkdir()
stop=threading.Event();lock=threading.Lock();counts={};errors={};temps=[];children=[];opened=[];started=time.monotonic();deadline=started+seconds
boot=pathlib.Path('/proc/sys/kernel/random/boot_id').read_text();(D/'boot-id.txt').write_text(boot)
controls={str(p):p.read_text() for p in pathlib.Path('/sys/devices/system/cpu/cpufreq').glob('policy*/scaling_max_freq')};controls.update({str(p):p.read_text() for p in pathlib.Path('/sys/class/thermal').glob('thermal_zone*/trip_point_*_temp')})
(D/'controls-before.json').write_text(json.dumps(controls,indent=2)+'\n')
before=subprocess.check_output(['dmesg'],text=True);(D/'dmesg-before.txt').write_text(before);last=max([float(x) for x in re.findall(r'^\[\s*([0-9.]+)\]',before,re.M)],default=0)
def irq():return sum(sum(map(int,l.split()[1:9])) for l in pathlib.Path('/proc/interrupts').read_text().splitlines() if 'rga3' in l)
i0=irq();(D/'interrupts-before.txt').write_bytes(pathlib.Path('/proc/interrupts').read_bytes())
def fail(name,message):
 with lock:
  errors[name]=message;(D/'first-failures.json').write_text(json.dumps({'elapsed':time.monotonic()-started,'counts':counts,'errors':errors},indent=2)+'\n')
 stop.set();(T/'tracing_on').write_text('0')
def kill(p,sig):
 try:os.killpg(p.pid,sig)
 except ProcessLookupError:pass
def worker(name,kind):
 counts[name]=0;d=D/name;d.mkdir();os.chown(d,1000,1000)
 cmd=(['/usr/local/bin/with-panvk',str(P/'remaining/vulkan/vulkan-offscreen'),str(P/'remaining/vulkan/offscreen.vert.spv'),str(P/'remaining/vulkan/offscreen.frag.spv')] if kind=='vulkan' else ['/usr/local/bin/with-rusticl',str(P/'remaining/opencl/opencl-probe')])
 try:
  with (d/'iterations.jsonl').open('w') as log:
   while time.monotonic()<deadline and not stop.is_set():
    p=subprocess.Popen(['runuser','-u','orangepi','--']+cmd,cwd=d,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,start_new_session=True)
    try:out,_=p.communicate(timeout=45)
    except subprocess.TimeoutExpired:
     kill(p,signal.SIGTERM)
     try:out,_=p.communicate(timeout=5)
     except subprocess.TimeoutExpired:kill(p,signal.SIGKILL);out,_=p.communicate(timeout=5)
     (d/'failed.log').write_text(out);raise RuntimeError('GPU userspace task timeout')
    rows=[json.loads(x) for x in out.splitlines() if x.startswith('{')];good=p.returncode==0 and len(rows)==1 and rows[0].get('result')=='PASS' and 'Mali-G610' in rows[0].get('device','')
    if not good:(d/'failed.log').write_text(out);raise RuntimeError('GPU result validation failure rc='+str(p.returncode))
    log.write(json.dumps({'iteration':counts[name],'elapsed':round(time.monotonic()-started,4),'result':rows[0]})+'\n');log.flush();counts[name]+=1
 except BaseException:fail(name,traceback.format_exc())
def monitor():
 while time.monotonic()<deadline and not stop.is_set():
  dmesg=subprocess.check_output(['dmesg'],text=True);new='\n'.join(l for l in dmesg.splitlines() if (m:=re.match(r'^\[\s*([0-9.]+)\]',l)) and float(m[1])>last)
  if re.search(r'job timeout|Oops:|BUG:|WARNING:|Page fault|reset failed|synchronous external abort',new,re.I):fail('kernel',new);break
  values={(z/'type').read_text().strip():int((z/'temp').read_text()) for z in pathlib.Path('/sys/class/thermal').glob('thermal_zone*')};temps.append(values)
  if max(values.values())>=90000:fail('temperature',str(values));break
  (D/'progress.json').write_text(json.dumps({'elapsed':round(time.monotonic()-started,3),'counts':counts,'errors':errors,'temperatures_mC':values},indent=2)+'\n');stop.wait(5)
try:
 (T/'buffer_size_kb').write_text('2048');(T/'trace_clock').write_text('mono');(T/'events/gpu_scheduler/enable').write_text('1');(T/'tracing_on').write_text('1')
 for name,cmd in [('stress',['nice','-n','10','taskset','-c','0-7','stress-ng','--cpu','8','--cpu-method','all','--vm','1','--vm-bytes','256M','--vm-keep','--verify','--timeout',str(seconds)+'s','--metrics-brief']),('cyclictest',['taskset','-c','0-7','cyclictest','-m','-a4','--mainaffinity=0','-p95','-i1000','-D',str(seconds),'-q'])]:
  f=(D/(name+'.log')).open('w');opened.append(f);children.append((name,subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)))
 with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
  futures=[pool.submit(worker,kind+str(i),kind) for kind in ['vulkan','opencl'] for i in range(2)]+[pool.submit(monitor)]
  for f in futures:f.result()
finally:
 for name,p in children:
  if errors:kill(p,signal.SIGTERM)
  try:rc=p.wait(timeout=20)
  except subprocess.TimeoutExpired:kill(p,signal.SIGKILL);rc=p.wait(timeout=5);errors[name]='cleanup deadline'
  if rc and not errors:errors[name]='returncode '+str(rc)
 for f in opened:f.close()
 (T/'tracing_on').write_text('0');(D/'gpu-trace.txt').write_bytes((T/'trace').read_bytes());(T/'events/gpu_scheduler/enable').write_text('0');T.rmdir()
 (D/'dmesg-after.txt').write_bytes(subprocess.check_output(['dmesg']));(D/'interrupts-after.txt').write_bytes(pathlib.Path('/proc/interrupts').read_bytes())
 added='\n'.join(l for l in (D/'dmesg-after.txt').read_text().splitlines() if (m:=re.match(r'^\[\s*([0-9.]+)\]',l)) and float(m[1])>last)
 if re.search(r'job timeout|Oops:|BUG:|WARNING:|Page fault|reset failed|synchronous external abort',added,re.I):errors['kernel_final']=added
 if irq()!=i0:errors['RGA']='Unexpected RGA hardware work during isolation'

 changed={k:pathlib.Path(k).read_text() for k,v in controls.items() if pathlib.Path(k).read_text()!=v}
 if changed:errors['controls']=changed
 rt=(D/'cyclictest.log').read_text();m=re.search(r'Max:\s*(\d+)',rt)
 result={'result':'FAIL' if errors else 'PASS','boot_id':boot.strip(),'requested_seconds':seconds,'elapsed_seconds':round(time.monotonic()-started,3),'counts':counts,'errors':errors,'rga_irq_delta':irq()-i0,'cpu_caps_and_thermal_trips_unchanged':not changed,'max_temperature_mC':max((max(t.values()) for t in temps),default=None),'cyclictest_max_us':int(m[1]) if m else None,'scope':'GPU-only2Vulkan+2OpenCL workers plus CPU/VM/RT; no RGA ioctl; explicit timeout/fault failure'}
 (D/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result),flush=True)
raise SystemExit(0 if result['result']=='PASS' else 1)
