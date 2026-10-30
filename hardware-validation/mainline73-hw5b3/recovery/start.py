#!/usr/bin/python3
from pathlib import Path
import subprocess,os,json
subprocess.run(['/usr/local/lib/rk3588-hw5b3/matches.py'],check=True)
for index,minimum,cap in [(0,1008000,1800000),(4,1200000,1200000),(6,1200000,1200000)]:
 d=Path('/sys/devices/system/cpu/cpufreq')/('policy'+str(index))
 assert int((d/'cpuinfo_max_freq').read_text())<=cap
 (d/'scaling_min_freq').write_text(str(minimum));(d/'scaling_max_freq').write_text(str(cap));(d/'scaling_governor').write_text('ondemand')
 assert int((d/'scaling_max_freq').read_text())<=cap
 assert int((d/'scaling_min_freq').read_text())==minimum
for mod in ['sm3','rk_crypto2','rockchip_vdec7','rk_vcodec','rga3','rknpu','snd_soc_es8328_i2c']:
 subprocess.run(['modprobe',mod],check=True)
for addr in ['fdbd0000.rkvenc-core','fdb90000.jpegd','fdbb0000.iep','fdb60000.rga','fdab0000.npu']:
 assert (Path('/sys/bus/platform/devices')/addr/'driver').is_symlink(),addr
for typ,passive in [('center-thermal',75000),('npu-thermal',75000)]:
 zs=[p for p in Path('/sys/class/thermal').glob('thermal_zone*') if (p/'type').read_text().strip()==typ];assert len(zs)==1
 z=zs[0];trips={(f.read_text().strip(),int(f.with_name(f.name.replace('_type','_temp')).read_text())) for f in z.glob('trip_point_*_type')}
 assert ('passive',passive) in trips and ('critical',115000) in trips
 assert list(z.glob('cdev[0-9]*'));(z/'policy').write_text('step_wise')
assert Path('/sys/class/devfreq/fdab0000.npu/available_frequencies').read_text().split()==['100000000','200000000']
for p in [Path('/dev/rga'),Path('/dev/mpp_service')]+list(Path('/dev/dri').glob('renderD*')):
 assert p.is_char_device(),str(p);os.chown(p,0,44);os.chmod(p,0o660)
print('HW5B3_MODULES_CAPS_THERMAL_ACTIVE')
