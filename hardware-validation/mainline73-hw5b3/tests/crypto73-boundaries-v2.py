from pathlib import Path
import hashlib,json,re,subprocess,os
D=Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-crypto73-boundaries-v2');D.mkdir(parents=True,exist_ok=False);mod=Path('/home/orangepi/all-drivers-tests/rkcrypto_boundary73.ko');assert hashlib.sha256(mod.read_bytes()).hexdigest()=='6445386eb984201bce592bb8ea02bd5cbd52141604b282e244c92d5da8a12831'
expected=json.loads(Path('/home/orangepi/all-drivers-tests/crypto73-boundary-expected.json').read_text());rows=[];p=Path('/proc/sys/crypto/af_alg_restrict');old=p.read_text();assert old.strip()=='1'
def stat(name):
 s=Path('/sys/kernel/debug/fe370000.crypto/stats').read_text();m=re.search(r'^'+re.escape(name)+r' \S+ reqs=(\d+) fallback=(\d+)',s,re.M);assert m;return list(map(int,m.groups()))
def irq():
 a=[l for l in Path('/proc/interrupts').read_text().splitlines() if 'rk-crypto' in l];assert len(a)==1;return sum(map(int,a[0].split(':',1)[1].split()[:os.cpu_count()]))
for i,v in enumerate(expected):
 assert not Path('/sys/module/rkcrypto_boundary73').exists();b=stat(v['driver']);ib=irq()
 try:
  subprocess.run(['insmod',str(mod),'case_index='+str(i)],check=True,timeout=30)
  assert int(Path('/sys/module/rkcrypto_boundary73/parameters/completed_jobs').read_text())==v['jobs']
  a=stat(v['driver']);delta=[y-x for x,y in zip(b,a)];di=irq()-ib
  assert delta==[v['hardware'],v['fallback']],(i,v,delta)
  # Each DMA descriptor can interrupt; a multi-SG request is not one IRQ.
  limit=v['hardware']*max(1,(v['bytes']+4095)//4096)
  assert (v['hardware']<=di<=limit if v['hardware'] else di==0),(i,v,di,limit)
  row={'case':i,**v,'actual_request_fallback_delta':delta,'irq_delta':di,'result':'PASS'};rows.append(row);(D/'progress.json').write_text(json.dumps(rows,indent=2)+'\n');print(json.dumps(row),flush=True)
 finally:
  if Path('/sys/module/rkcrypto_boundary73').exists():subprocess.run(['rmmod','rkcrypto_boundary73'],check=True,timeout=15)
 assert p.read_text()==old
assert len(rows)==18;r={'result':'PASS','boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'cases':rows,'af_alg_restrict_unchanged':True,'hardware_requests':sum(v['hardware'] for v in rows),'software_fallback_requests':sum(v['fallback'] for v in rows),'scope':'same18 boundary groups via fixed in-kernel API cases; zero/single/multi SG and unaligned destination; no arbitrary user crypto API'};(D/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
