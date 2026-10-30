#!/usr/bin/env python3
"""Root coordinates bounded, normal-user, single-variable RGA diagnostics."""
import concurrent.futures
import json
import os
from pathlib import Path
import re
import subprocess
import time
import traceback

P = Path('/home/orangepi/hw-verify-20261027/rga-followup')
D = Path('/home/orangepi/hw-verify-20261027/rga-clockfix/matrix-core1')
D.mkdir(parents=True,exist_ok=True)
PAR = Path('/sys/module/rga3/parameters')
ITERATIONS = int(os.environ.get('RGA_MATRIX_ITERATIONS','50'))
assert 1 <= ITERATIONS <= 2000
cases = ['padded-roi-upscale','padded-nv12-roi-upscale']
variants = [
    ('A1-forced-logic', False, {'RGA_OBSERVE_INPUT':'1'},100),
    ('B1-gated-logic', True, {'RGA_OBSERVE_INPUT':'1'},500),
    ('A2-forced-logic', False, {'RGA_OBSERVE_INPUT':'1'},100),
    ('B2-gated-logic', True, {'RGA_OBSERVE_INPUT':'1'},500),
    ('B3-gated-uncached', True, {'RGA_OBSERVE_INPUT':'1','RGA_RUN_AS_ROOT':'1','RGA_HEAP':'/dev/dma_heap/cma-uncached'},250),
]


def counters():
    return {p.name:int(p.read_text()) for p in PAR.glob('diagnostic_irq_*')}

def irq():
    return sum(sum(map(int,l.split()[1:9])) for l in Path('/proc/interrupts').read_text().splitlines() if 'rga3' in l)

def worker(variant, case, env, worker_id):
    target=D/variant/case/str(worker_id)
    target.mkdir(parents=True,exist_ok=True)
    os.chown(target,1000,1000)
    results=[]
    for iteration in range(ITERATIONS):
        current=target/f'{iteration:04}'
        current.mkdir(exist_ok=True)
        os.chown(current,1000,1000)
        cmd=(['env'] if env.get('RGA_RUN_AS_ROOT') else ['runuser','-u','orangepi','--','env'])+['RGA_CASE='+case]
        cmd += [k+'='+v for k,v in env.items()]
        cmd += [str(P/'rga3-diagnostic-observer'),'1','concurrent']
        x=subprocess.run(cmd,cwd=current,timeout=20,capture_output=True,text=True)
        (current/'run.log').write_text(x.stdout+x.stderr)
        rows=[json.loads(l) for l in x.stdout.splitlines() if l.startswith('{')]
        assert len(rows)==1,(variant,case,iteration,x.returncode,x.stderr[-1000:])
        row=rows[0]
        assert row['api_status']==1 and row['result'] in ('PASS','FAIL'),row
        assert row['guard_untouched'],row
        row.update(iteration=iteration,worker=worker_id,returncode=x.returncode)
        results.append(row)
    return results

before=subprocess.check_output(['dmesg'],text=True)
(D/'dmesg-before.txt').write_text(before)
(D/'boot-id.txt').write_text(Path('/proc/sys/kernel/random/boot_id').read_text())
summaries=[]
try:
    for name,clear_logic,env,ITERATIONS in variants:
        frame=readback=False
        for n,v in [('diagnostic_upscale',True),('diagnostic_clear_logic',clear_logic),('diagnostic_frame_only',frame),('diagnostic_readback',readback),('diagnostic_ram_clock',bool(env.get('KERNEL_RAM_CLOCK'))),('diagnostic_no_auto_reset',bool(env.get('KERNEL_NO_AUTO_RESET')))]:
            (PAR/n).write_text('Y' if v else 'N')
        time.sleep(.1)
        c0=counters();i0=irq();rows=[];start=time.monotonic()
        for case in cases:
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                jobs=[pool.submit(worker,name,case,env,w) for w in range(2)]
                for j in jobs:rows.extend(j.result())
        time.sleep(.1)
        c1=counters();delta=irq()-i0
        assert delta==2*ITERATIONS*len(cases),(name,delta)
        summary={'variant':name,'workers':2,'iterations_each_case':ITERATIONS,
            'hardware_jobs':len(rows),'irq_delta':delta,'elapsed_seconds':round(time.monotonic()-start,3),
            'irq_status_counts':{k:c1[k]-v for k,v in c0.items()},
            'cases':{case:{'jobs':sum(r['case']==case for r in rows),
                'pixel_failures':sum(r['case']==case and r['result']=='FAIL' for r in rows),
                'worst_abs_difference':max(r['max_abs_difference'] for r in rows if r['case']==case)} for case in cases},
            'all_destination_guards_untouched':all(r['guard_untouched'] for r in rows),
            'parameters':{'clear_logic':clear_logic,'frame_only':frame,'readback':readback,**env}}
        (D/name/'results.json').write_text(json.dumps({'summary':summary,'cases':rows},indent=2)+'\n')
        summaries.append(summary)
        (D/'progress.json').write_text(json.dumps(summaries,indent=2)+'\n')
        print(json.dumps(summary),flush=True)
        after=subprocess.check_output(['dmesg'],text=True)
        last=max([float(t) for t in re.findall(r'^\[\s*([0-9.]+)\]',before,re.M)],default=0)
        added='\n'.join(l for l in after.splitlines() if (m:=re.match(r'^\[\s*([0-9.]+)\]',l)) and float(m[1])>last)
        assert not re.search(r'Oops:|BUG:|WARNING:|Page fault|IOMMU.*\bfault\b|reset failed|timeout|synchronous external abort',added,re.I),added[-2000:]
except BaseException:
    (D/'error.txt').write_text(traceback.format_exc())
    raise
finally:
    for n in ['diagnostic_upscale','diagnostic_clear_logic','diagnostic_frame_only','diagnostic_readback','diagnostic_ram_clock','diagnostic_no_auto_reset']:
        (PAR/n).write_text('N')
    (D/'dmesg-after.txt').write_bytes(subprocess.check_output(['dmesg']))
    (D/'diagnostic-switches-final.json').write_text(json.dumps({p.name:p.read_text().strip() for p in PAR.glob('diagnostic*')},indent=2)+'\n')
    (D/'result.json').write_text(json.dumps({'status':'DIAGNOSTIC_MEASUREMENTS','summaries':summaries,
        'scope':'Pixel failures deliberately measured; diagnostic results are not production acceptance. All switches restored false; native IOMMU and error guards retained.'},indent=2)+'\n')
