from pathlib import Path
import subprocess,json,re
D=Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-additional73');D.mkdir(exist_ok=False);P=Path('/home/orangepi/all-drivers-tests/additional73-tests');rows=[]
for name,cmd in [('npu-int8-dma',['python3','npu-int8-dma.py']),('npu-cooling',['python3','npu-cooling.py']),('rga2',['bash','rga2.sh']),('phc',['python3','phc.py'])]:
 before=Path('/proc/interrupts').read_text();r=subprocess.run([cmd[0],str(P/cmd[1])],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120);(D/(name+'.log')).write_text(r.stdout);print(name,r.returncode,r.stdout[-600:],flush=True);assert r.returncode==0
 if name=='rga2':
  def irq(s):return sum(sum(map(int,l.split()[1:9])) for l in s.splitlines() if 'fdb80000.rga' in l)
  delta=irq(Path('/proc/interrupts').read_text())-irq(before);assert delta==2,delta;(D/'rga2/irq-proof.json').write_text(json.dumps({'result':'PASS','irq_delta':delta}))
 assert Path('/proc/sys/kernel/tainted').read_text().strip()=='4096'
 rows.append(name)
(D/'result.json').write_text(json.dumps({'result':'PASS','checks':rows,'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip()},indent=2))
