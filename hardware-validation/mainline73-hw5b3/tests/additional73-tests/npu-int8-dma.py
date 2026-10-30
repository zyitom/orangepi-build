from pathlib import Path
import subprocess,json,hashlib
p=Path('/home/orangepi/rknn250-iso');o=Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-additional73/npu-int8-dma');o.mkdir(exist_ok=False)
assert hashlib.sha256(Path('/lib/modules/7.3.0-hw5b/extra/rknpu.ko').read_bytes()).hexdigest()=='fa49f3101c27f0cd16e8dffa60a97df77f896f54e923a4f7e927c820a25e6531'
def irq():return [sum(map(int,l.split()[1:9])) for l in Path('/proc/interrupts').read_text().splitlines() if 'fdab0000.npu' in l]
res=[]
for kind,bin,repeat in [('int8','matmul_int8_test',50),('external-normal','rknn_matmul_dmaheap_bind_after',10),('external-native','rknn_matmul_dmaheap_native',10)]:
 for core in range(3):
  a=irq();args=['--core',str(core)] if kind=='int8' else ['--core'+str(core)]
  r=subprocess.run(['runuser','-u','orangepi','--','with-rknn',str(p/'tests/c-src'/bin),*args,'--repeat',str(repeat)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=30);(o/f'{kind}-core{core}.log').write_text(r.stdout);assert r.returncode==0,r.stdout;delta=[y-x for x,y in zip(a,irq())];assert delta[core]==(repeat if kind=='int8' else repeat*2) and sum(delta)==delta[core],delta;res.append({'kind':kind,'core':core,'irq_delta':delta,'exit':0})
a=irq();node=next(x for x in Path('/sys/class/drm').glob('renderD*') if (x/'device/driver').resolve().name=='RKNPU');r=subprocess.run([str(p/'tests/c-src/rknpu_guards'),'/dev/dri/'+node.name],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=20);(o/'guards.log').write_text(r.stdout);assert r.returncode==0 and irq()==a,r.stdout
r={'result':'PASS','boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'results':res,'negative_cases':24,'negative_case_irq_delta':[0,0,0]};(o/'result.json').write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True)
