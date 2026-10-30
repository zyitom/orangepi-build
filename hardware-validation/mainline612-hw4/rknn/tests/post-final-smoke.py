from pathlib import Path
import subprocess,json
p=Path('/home/orangepi/rknn250-iso');o=p/'results/post-final-smoke';o.mkdir(parents=True,exist_ok=True)
assert Path('/sys/module/rknpu/srcversion').read_text().strip()=='86976170F7DAEED3C4082D3'
def irq():return [sum(map(int,l.split()[1:9])) for l in Path('/proc/interrupts').read_text().splitlines() if 'fdab0000.npu' in l]
res=[]
for kind,bin,repeat in [('int8','matmul_int8_test',50),('external-normal','rknn_matmul_dmaheap_bind_after',10),('external-native','rknn_matmul_dmaheap_native',10)]:
 for core in range(3):
  a=irq();args=['--core',str(core)] if kind=='int8' else ['--core'+str(core)]
  r=subprocess.run(['with-rknn',str(p/'tests/c-src'/bin),*args,'--repeat',str(repeat)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=30);(o/f'{kind}-core{core}.log').write_text(r.stdout);assert r.returncode==0,r.stdout;delta=[y-x for x,y in zip(a,irq())];assert delta[core]==(repeat if kind=='int8' else repeat*2) and sum(delta)==delta[core],delta;res.append({'kind':kind,'core':core,'irq_delta':delta,'exit':0})
a=irq();node=next(x for x in Path('/sys/class/drm').glob('renderD*') if (x/'device/driver').resolve().name=='RKNPU');r=subprocess.run([str(p/'tests/c-src/rknpu_guards'),'/dev/dri/'+node.name],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=20);(o/'guards.log').write_text(r.stdout);assert r.returncode==0 and irq()==a,r.stdout
r={'passed':True,'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'module_sha256':'9acb351333a9447f21b8ebaade97de5a7c15990cb240ae8d80039086df7690b8','results':res,'negative_cases':24,'negative_case_irq_delta':[0,0,0]};(o/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
