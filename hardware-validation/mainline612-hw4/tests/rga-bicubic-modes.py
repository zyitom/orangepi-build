#!/usr/bin/env python3
"""Run TRM-defined BIC modes while idle, then restore all diagnostic parameters."""
import hashlib,json,os,pathlib,subprocess,time
D=pathlib.Path('/home/orangepi/hw-verify-20261027/rga-gpu-repair/bicubic-raw')
D.mkdir(exist_ok=False)
P=pathlib.Path('/sys/module/rga3/parameters')
B=pathlib.Path('/home/orangepi/hw-verify-20261027/rga-gpu-repair/rga-diagnostic-boot')
controls={str(p):p.read_text() for p in pathlib.Path('/sys/devices/system/cpu/cpufreq').glob('policy*/scaling_max_freq')}
controls.update({str(p):p.read_text() for p in pathlib.Path('/sys/class/thermal').glob('thermal_zone*/trip_point_*_temp')})
assert (P/'diagnostic_force_logic').read_text().strip()=='N'
assert (P/'diagnostic_no_auto_reset').read_text().strip()=='N'
assert (P/'diagnostic_ram_clock').read_text().strip()=='N'
saved={p:p.read_text() for p in [P/'diagnostic_upscale',P/'diagnostic_bic_mode']}
metadata={'boot_id':pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'uname':subprocess.check_output(['uname','-a'],text=True).strip(),'module_sha256':hashlib.sha256(pathlib.Path('/usr/local/lib/rk3588-rga3-hw4/rga3.ko').read_bytes()).hexdigest(),'controls_before':controls,'modes':{},'qualification':'Characterization only; integrity pass is not geometry qualification'}
(D/'dmesg-before.txt').write_bytes(subprocess.check_output(['dmesg']))
try:
    (P/'diagnostic_upscale').write_text('Y')
    for mode,name in [(0,'Precise'),(1,'Spline'),(2,'Catrom'),(3,'Mitchell')]:
        (P/'diagnostic_bic_mode').write_text(str(mode))
        m=D/('mode'+str(mode));m.mkdir();os.chown(m,1000,1000)
        start=time.monotonic()
        p=subprocess.run(['runuser','-u','orangepi','--',str(B/'rga-bicubic-probe'),str(m/'sample')],cwd=m,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
        (m/'run.log').write_text(p.stdout)
        rows=[json.loads(l) for l in p.stdout.splitlines() if l.startswith('{')]
        metadata['modes'][str(mode)]={'name':name,'returncode':p.returncode,'cases':len(rows),'integrity_failures':sum(v['integrity_result']!='PASS' for v in rows),'seconds':round(time.monotonic()-start,3)}
        (D/'progress.json').write_text(json.dumps(metadata,indent=2)+'\n')
        if p.returncode:break
finally:
    for p,v in saved.items():p.write_text(v)
    metadata['diagnostic_parameters_restored']=all(p.read_text()==v for p,v in saved.items())
    metadata['controls_unchanged']=all(pathlib.Path(p).read_text()==v for p,v in controls.items())
    metadata['irq_counters']={p.name:p.read_text().strip() for p in P.glob('diagnostic_irq_*')}
    (D/'dmesg-after.txt').write_bytes(subprocess.check_output(['dmesg']))
    (D/'result.json').write_text(json.dumps(metadata,indent=2)+'\n')
    print(json.dumps(metadata),flush=True)
assert len(metadata['modes'])==4 and all(v['cases']==210 and v['integrity_failures']==0 and v['returncode']==0 for v in metadata['modes'].values())
assert metadata['diagnostic_parameters_restored'] and metadata['controls_unchanged']
