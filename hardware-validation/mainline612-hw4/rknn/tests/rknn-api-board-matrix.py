from pathlib import Path
import subprocess,json,time,sys,concurrent.futures,os
p=Path('/home/orangepi/rknn250-iso');out=p/'results'/os.environ.get('RKNN_MATRIX_OUTPUT','api-matrix-final');out.mkdir(exist_ok=True,parents=True)
def irqs():
 lines=[l for l in Path('/proc/interrupts').read_text().splitlines() if 'fdab0000.npu' in l]
 assert len(lines)==3,lines
 return [sum(map(int,l.split()[1:9])) for l in lines]
a=[str(p/'tests/assets/rknn_api_test_rk3588.rknn'),str(p/'tests/assets/input_f32.bin'),str(p/'tests/assets/ref_out_f32.bin')]
results=[]
for core in range(3):
 for kind in ['c','python','matmul']:
  before=irqs()
  if kind=='c':cmd=['with-rknn',str(p/'tests/c-src/rknn_api_test'),*a,'--repeat','30','--core',str(core)]
  elif kind=='python':cmd=['with-rknn','python3',str(p/'tests/python/rknnlite_test.py'),*a,'--repeat','20','--core',str(core)]
  else:cmd=['with-rknn',str(p/'tests/c-src/rknn_matmul_test'),'--repeat','20','--core',str(core)]
  start=time.monotonic();r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=45);(out/f'{kind}-core{core}.log').write_text(r.stdout);delta=[b-a for a,b in zip(before,irqs())];item={'kind':kind,'core':core,'exit':r.returncode,'irq_delta':delta,'seconds':time.monotonic()-start,'log':f'{kind}-core{core}.log'};results.append(item);print(json.dumps(item),flush=True)
  if r.returncode or delta[core]<=0:(out/'result.json').write_text(json.dumps({'passed':False,'results':results},indent=2)+'\n');sys.exit(1)
# Concurrent independent contexts, each pinned to one distinct physical core.
before=irqs()
def run_core(core):
 r=subprocess.run(['with-rknn',str(p/'tests/c-src/rknn_api_test'),*a,'--repeat','100','--core',str(core)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=60);(out/f'concurrent-core{core}.log').write_text(r.stdout);return r.returncode
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:codes=list(pool.map(run_core,range(3)))
delta=[b-a for a,b in zip(before,irqs())];assert codes==[0]*3 and all(x>0 for x in delta),(codes,delta)
results.append({'kind':'concurrent-3-contexts','cores':[0,1,2],'exits':codes,'irq_delta':delta,'inferences_each':100})
r=subprocess.run(['with-rknn',str(p/'tests/c-src/rknn_api_test'),*a,'--negative'],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=20);(out/'negative-runtime.log').write_text(r.stdout);assert r.returncode==0,r.stdout
(out/'result.json').write_text(json.dumps({'passed':True,'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'results':results},indent=2)+'\n');print('API_MATRIX_PASS',flush=True)
