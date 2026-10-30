#!/bin/bash
set -euo pipefail
D=/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-hw5b3-internal/dma73
mkdir -p "$D"
[ ! -d /sys/module/dmatest73 ]
uname -a > "$D/uname.txt"
dmesg > "$D/dmesg-before.txt"
cp /proc/interrupts "$D/irq-before.txt"
cleanup(){ if [ -d /sys/module/dmatest73 ]; then rmmod dmatest73; fi; }
trap cleanup EXIT
for controller in fea10000.dma-controller fea30000.dma-controller fed10000.dma-controller; do
 timeout 40 insmod /home/orangepi/all-drivers-tests/resume-current-model-20261029-121920-hw5b3-internal/dmatest73.ko device="$controller" max_channels=0 iterations=1000 test_buf_size=32768 timeout=2000 run=1 wait=1
 [ "$(cat /sys/module/dmatest73/parameters/wait)" = Y ]
 rmmod dmatest73
done
dmesg > "$D/dmesg-after.txt"
cp /proc/interrupts "$D/irq-after.txt"
python3 - "$D" <<'INNER'
import sys,pathlib,json,re
p=pathlib.Path(sys.argv[1]);before=(p/'dmesg-before.txt').read_text();last=max(float(x) for x in re.findall(r'^\[\s*([0-9.]+)\]',before,re.M));s='\n'.join(l for l in (p/'dmesg-after.txt').read_text().splitlines() if (m:=re.match(r'^\[\s*([0-9.]+)\]',l)) and float(m[1])>last);(p/'dmesg-delta.txt').write_text(s+'\n')
assert not re.search(r'Oops:|\bBUG:|WARNING:|timeout|[1-9][0-9]* failures',s,re.I),s
rows=re.findall(r'(dma[0-9]+chan[0-9]+)-copy[0-9]+: summary ([0-9]+) tests, ([0-9]+) failures',s)
assert len(rows)>=9 and len({x[0] for x in rows})==len(rows) and len({x[0].split('chan')[0] for x in rows})==3,rows
assert all(n=='1000' and e=='0' for _,n,e in rows),rows
j={'result':'PASS','source':'unmodified official Linux7.3 dmatest','controllers':3,'channels_tested':len(rows),'all_available_channels_requested':True,'test_buf_size':32768,'noverify':False,'polled':False,'channels':[{'name':n,'tests':int(t),'failures':int(e)} for n,t,e in rows]};(p/'result.json').write_text(json.dumps(j,indent=2)+'\n');print(json.dumps(j))
INNER
