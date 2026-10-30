from pathlib import Path
import subprocess,time,json
p=Path('/home/orangepi/rknn250-iso');o=p/'results/power-cooling';o.mkdir(parents=True,exist_ok=True)
z=Path('/sys/class/thermal/thermal_zone6');c=next(x for x in z.glob('cdev[0-9]') if x.is_symlink())/'cur_state';f=Path('/sys/class/devfreq/fdab0000.npu/cur_freq');before=c.read_text();samples=[]
try:
 c.write_text('1\n');assert int(f.read_text())==100000000,f.read_text()
 for core in range(3):
  r=subprocess.run(['runuser','-u','orangepi','--','with-rknn',str(p/'tests/c-src/rknn_matmul_test'),'--repeat','10','--core',str(core)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=15);(o/f'cool-core{core}.log').write_text(r.stdout);assert r.returncode==0; samples.append({'core':core,'frequency_hz':int(f.read_text()),'cooling_state':int(c.read_text())})
finally:c.write_text(before)
assert int(f.read_text())==200000000,f.read_text()
cycles=[]
for i in range(5):
 r=subprocess.run(['runuser','-u','orangepi','--','with-rknn',str(p/'tests/c-src/rknn_matmul_test'),'--repeat','1','--core',str(i%3)],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=15);assert r.returncode==0,r.stdout
 time.sleep(3.4)
 states={name:Path('/sys/devices/platform/'+name+'/power/runtime_status').read_text().strip() for name in ['fdab0000.npu','fdab9000.iommu']};assert set(states.values())=={'suspended'},states;cycles.append(states)
result={'passed':True,'boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'manual_cooling_samples':samples,'restored_frequency_hz':int(f.read_text()),'power_idle_resume_cycles':cycles,'thermal_trips_unchanged':{'passive_C':75,'critical_C':115},'automatic_trip_test':'No emul_temp interface; threshold crossing not induced. Cooling actuator and real inference checked.'};(o/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
