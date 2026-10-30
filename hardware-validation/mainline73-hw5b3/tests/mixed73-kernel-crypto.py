#!/usr/bin/env python3
"""Bounded CPU/VM/RT + independently checked GPU/NPU/media/RGA/Crypto load."""
import concurrent.futures,hashlib,json,os,pathlib,re,signal,subprocess,threading,time,traceback
P=pathlib.Path('/home/orangepi/hw-verify-20261027');D=pathlib.Path(os.environ.get('SOAK_OUTPUT_DIR',str(P/'remaining/soak')));D.mkdir(parents=True,exist_ok=True)
T=pathlib.Path('/run/all-drivers-mixed-soak');T.mkdir(exist_ok=True);os.chown(T,1000,1000)
seconds=int(os.environ.get('SOAK_SECONDS','1800'));assert 30<=seconds<=3600
start=time.monotonic();deadline=start+seconds;stop=threading.Event();counts={};failure={};temperatures=[];lock=threading.Lock()
(D/'dmesg-before.txt').write_bytes(subprocess.check_output(['dmesg']));(D/'irq-before.txt').write_bytes(pathlib.Path('/proc/interrupts').read_bytes())
(D/'boot-id.txt').write_text(pathlib.Path('/proc/sys/kernel/random/boot_id').read_text())
def run(cmd,log,timeout=90):
 with log.open('w') as f:subprocess.run(cmd,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=timeout,cwd=T)
def user(cmd):return ['runuser','-u','orangepi','--']+cmd
def signal_child_group(p,sig):
 try:os.killpg(p.pid,sig)
 except ProcessLookupError:pass
G='/home/orangepi/v4l2-request-iso/bin/gst-launch-1.0'
def decoder(name,asset,parser,factory,fmt):
 out=T/(name+'.raw')
 run(user(['/usr/local/bin/with-v4l2-crop','timeout','50',G,'-q','-e','filesrc','location='+str(P/asset),'!',parser,'!',factory,'!','videoconvert','dither=none','!','video/x-raw,format='+fmt,'!','filesink','location='+str(out)]),T/(name+'.log'),60)
 reference=P/('remaining/media/assets/main10-640-b12.h265.cpu' if name=='main10' else 'codec-assets/hevc-inter-bframes-cpu.i420')
 assert out.read_bytes()==reference.read_bytes(),name+' exact pixels'
def encoder(codec,kind):
 out=T/('encoded.'+codec);decoded=T/('encoded-'+codec+'.i420')
 run(user(['/usr/local/bin/with-mpp','timeout','40','/home/orangepi/mpp-7916-iso/bin/mpi_enc_test','-i',str(P/'mpp-encoder0/input-128x96-3f.nv12'),'-o',str(out),'-w','128','-h','96','-f','0','-t',str(kind),'-n','3','-rc','2','-qc','10:10:10:10:10']),T/(codec+'-encoder.log'),50)
 run(['ffmpeg','-hide_banner','-v','error','-y','-threads','1','-c:v',codec,'-i',str(out),'-frames:v','3','-c:v','rawvideo','-threads','1','-pix_fmt','yuv420p','-f','rawvideo',str(decoded)],T/(codec+'-reference.log'),30)
 a,b=decoded.read_bytes(),(P/'codec-assets/input-128x96-3f.i420').read_bytes();assert len(a)==len(b)==55296
 for f in range(3):
  for offset,size in [(0,12288),(12288,3072),(15360,3072)]:
   pos=f*18432+offset;mse=sum((x-y)**2 for x,y in zip(a[pos:pos+size],b[pos:pos+size]))/size;assert mse<=25,(codec,f,offset,mse)
def task(name):
 if name=='rga3':
  run(user(['/usr/local/bin/with-rga', '/home/orangepi/rga1106-iso/rga3-extended','0','positive']),T/'rga3.log',30);assert 'TOTAL=12 FAILED=0' in (T/'rga3.log').read_text()
 elif name=='opencl':
  run(user(['/usr/local/bin/with-rusticl',str(P/'remaining/opencl/opencl-probe')]),T/'opencl.log',60);assert '"result":"PASS"' in (T/'opencl.log').read_text()
 elif name=='vulkan':
  run(user(['/usr/local/bin/with-panvk',str(P/'remaining/vulkan/vulkan-offscreen'),str(P/'remaining/vulkan/offscreen.vert.spv'),str(P/'remaining/vulkan/offscreen.frag.spv')]),T/'vulkan.log',40);assert '"result":"PASS"' in (T/'vulkan.log').read_text()
 elif name=='npu':
  q=pathlib.Path('/home/orangepi/rknn250-iso');assets=q/'tests/assets';fs=['rknn_api_test_rk3588.rknn','input_f32.bin','ref_out_f32.bin']
  def one(core):
   log=T/('npu-core'+str(core)+'.log')
   run(user(['/usr/local/bin/with-rknn',str(q/'tests/c-src/rknn_api_test')]+[str(assets/f) for f in fs]+['--repeat','30','--core',str(core)]),log,40)
   assert 'RESULT: PASS' in log.read_text()
  with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(one,range(3)))
 elif name=='crypto':
  run(['env','CRYPTO_TEST_OUTPUT_DIR='+str(T/'crypto'),'python3','/home/orangepi/all-drivers-tests/crypto73-kernel-test.py'],T/'crypto.log',30);assert 'HARDWARE_RESULTS_PASS' in (T/'crypto.log').read_text()
 elif name=='hevc':decoder('hevc','codec-assets/hevc-inter-bframes.h265','h265parse','v4l2slh265dec','I420')
 elif name=='main10':decoder('main10','remaining/media/assets/main10-640-b12.h265','h265parse','v4l2slh265dec','I420_10LE')
 elif name=='h264-encode':encoder('h264',7)
 elif name=='hevc-encode':encoder('hevc',16777220)
 else:raise AssertionError(name)
def worker(name):
 counts[name]=0
 try:
  while time.monotonic()<deadline and not stop.is_set():
   task(name)
   with lock:counts[name]+=1
   stop.wait(.1)
 except BaseException:
  with lock:
   failure[name]=traceback.format_exc()
   (D/'first-failures.json').write_text(json.dumps({'counts':counts,'failure':failure},indent=2)+'\n')
  stop.set()
def monitor():
 while time.monotonic()<deadline and not stop.is_set():
  values={ (z/'type').read_text().strip():int((z/'temp').read_text()) for z in pathlib.Path('/sys/class/thermal').glob('thermal_zone*') }
  temperatures.append({'elapsed':round(time.monotonic()-start,2),**values})
  if max(values.values())>=90000:failure['temperature']='load stopped at conservative90C';stop.set()
  (D/'progress.json').write_text(json.dumps({'elapsed_seconds':round(time.monotonic()-start,2),'counts':counts,'failure':failure,'temperature_mC':values},indent=2)+'\n')
  stop.wait(5)
# Preserve existing caps/governors/trips; test does not write any of them.
policy_before={str(p):p.read_text() for p in pathlib.Path('/sys/devices/system/cpu/cpufreq').glob('policy*/scaling_max_freq')}
thermal_before={str(p):p.read_text() for p in pathlib.Path('/sys/class/thermal').glob('thermal_zone*/trip_point_*_temp')}
(D/'controls-before.json').write_text(json.dumps({'cpu_effective_max_khz':policy_before,'thermal_trip_mC':thermal_before},indent=2)+'\n')
logs=[];children=[]
try:
 for name,cmd in [('stress',['nice','-n','10','taskset','-c','0-7','stress-ng','--cpu','8','--cpu-method','all','--vm','1','--vm-bytes','256M','--vm-keep','--verify','--timeout',str(seconds)+'s','--metrics-brief']),('cyclictest',['taskset','-c','0-7','cyclictest','-m','-a4','--mainaffinity=0','-p95','-i1000','-D',str(seconds),'-q'])]:
  f=(D/(name+'.log')).open('w');logs.append(f);children.append((name,subprocess.Popen(cmd,stdout=f,stderr=subprocess.STDOUT,start_new_session=True)))
 with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
  jobs=[pool.submit(worker,n) for n in ['rga3','opencl','vulkan','npu','crypto','hevc','main10','h264-encode','hevc-encode']];jobs.append(pool.submit(monitor))
  for j in jobs:j.result()
finally:
 for name,p in children:
  if failure and p.poll() is None:signal_child_group(p,signal.SIGTERM)
  try:rc=p.wait(timeout=60)
  except subprocess.TimeoutExpired:
   failure[name+'_cleanup']='process group exceeded cleanup deadline'
   signal_child_group(p,signal.SIGKILL)
   try:rc=p.wait(timeout=15)
   except subprocess.TimeoutExpired:rc=-999;failure[name+'_cleanup']='process group kill did not reap parent'
  if rc!=0:failure[name+'_returncode']=rc
 for f in logs:f.close()
(D/'dmesg-after.txt').write_bytes(subprocess.check_output(['dmesg']));(D/'irq-after.txt').write_bytes(pathlib.Path('/proc/interrupts').read_bytes());(D/'temperatures.json').write_text(json.dumps(temperatures,indent=2)+'\n')
# Only added post-start messages; dmesg can wrap, so use the starting timestamp.
before=(D/'dmesg-before.txt').read_text();last=max([float(x) for x in re.findall(r'^\[\s*([0-9.]+)\]',before,re.M)],default=0)
new='\n'.join(l for l in (D/'dmesg-after.txt').read_text().splitlines() if (m:=re.match(r'^\[\s*([0-9.]+)\]',l)) and float(m[1])>last)
(D/'dmesg-delta.txt').write_text(new+'\n')
if re.search(r'Oops:|\bBUG:|WARNING:|Page fault|reset failed|IOMMU.*\bfault\b|synchronous external abort|blocked for more than|job timeout',new,re.I):failure['kernel']='new kernel fault; see dmesg delta'
for p,v in {**policy_before,**thermal_before}.items():
 if pathlib.Path(p).read_text()!=v:failure[p]='guard/cap changed'
rt=(D/'cyclictest.log').read_text();m=re.search(r'Max:\s*(\d+)',rt)
if not m:failure['rt']='cyclictest did not report max'
r={'result':'PASS' if not failure and min(counts.values(),default=0)>0 else 'FAIL','requested_seconds':seconds,'elapsed_seconds':round(time.monotonic()-start,3),'counts':counts,'failures':failure,'cyclictest_cpu':4,'cyclictest_priority':95,'cyclictest_interval_us':1000,'cyclictest_max_us':int(m[1]) if m else None,'maximum_temperature_mC':max((max(v for k,v in t.items() if k!='elapsed') for t in temperatures),default=None),'frequency_caps_and_thermal_trips_unchanged':all(pathlib.Path(p).read_text()==v for p,v in {**policy_before,**thermal_before}.items()),'scope':'RKNN2.5 three concurrent contexts + librga1.10.6 + Mesa26.2.5 + codec/crypto/CPU/VM/RT; data checked each task; bounded test'}
(D/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
(D/'controls-after.json').write_text(json.dumps({'cpu_effective_max_khz':{p:pathlib.Path(p).read_text() for p in policy_before},'thermal_trip_mC':{p:pathlib.Path(p).read_text() for p in thermal_before}},indent=2)+'\n')
raise SystemExit(0 if r['result']=='PASS' else 1)
