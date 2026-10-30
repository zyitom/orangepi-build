from pathlib import Path
import subprocess,time,json
z=Path('/sys/class/thermal/thermal_zone6');p=Path('/home/orangepi/rknn250-iso');o=Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-additional73/npu-cooling');o.mkdir(parents=True,exist_ok=True)
t=next(f.with_name(f.name.replace('_type','_temp')) for f in z.glob('trip_point_*_type') if f.read_text().strip()=='passive');crit=next(f.with_name(f.name.replace('_type','_temp')) for f in z.glob('trip_point_*_type') if f.read_text().strip()=='critical');saved=t.read_text();assert int(saved)==75000 and int(crit.read_text())==115000
freq=Path('/sys/class/devfreq/fdab0000.npu/cur_freq');c=next(x for x in z.glob('cdev[0-9]') if x.is_symlink())/'cur_state';lower=max(20000,int((z/'temp').read_text())-1000);samples=[]
try:
 t.write_text(str(lower)+'\n')
 for i in range(40):
  if int(c.read_text())==1 and int(freq.read_text())==100000000:break
  time.sleep(.1)
 assert int(c.read_text())==1 and int(freq.read_text())==100000000
 for core in range(3):
  r=subprocess.run(['runuser','-u','orangepi','--','with-rknn',str(p/'tests/c-src/rknn_matmul_test'),'--repeat','10','--core',str(core)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=15);(o/f'core{core}.log').write_text(r.stdout);assert r.returncode==0,r.stdout;samples.append({'core':core,'frequency_hz':int(freq.read_text()),'cooling_state':int(c.read_text())})
finally:t.write_text(saved)
for i in range(40):
 if int(c.read_text())==0 and int(freq.read_text())==200000000:break
 time.sleep(.1)
assert int(t.read_text())==75000 and int(crit.read_text())==115000 and int(freq.read_text())==200000000
result={'passed':True,'method':'Temporarily lower passive trip below measured temperature; critical trip unchanged, no physical overheating','temporary_passive_mC':lower,'samples':samples,'passive_restored_mC':int(t.read_text()),'critical_mC':int(crit.read_text()),'restored_frequency_hz':int(freq.read_text())};(o/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
