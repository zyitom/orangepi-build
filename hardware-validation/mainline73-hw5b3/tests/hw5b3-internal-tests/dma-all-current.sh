#!/bin/bash
set -euo pipefail
D=/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-hw5b3-internal/dma-all-current
mkdir -p "$D"
cp /home/orangepi/all-drivers-tests/resume-current-model-20261029-121920-hw5b3-internal/dmatest612-current.ko "$D/dmatest612.ko"
cd "$D"
uname -a > uname.txt
cat /proc/sys/kernel/random/boot_id > boot-id.txt
dmesg > dmesg-before.txt
cp /proc/interrupts irq-before.txt
for controller in fea10000.dma-controller fea30000.dma-controller fed10000.dma-controller; do
  timeout 20 insmod ./dmatest612.ko device="$controller" max_channels=0 iterations=1000 test_buf_size=32768 timeout=2000 run=1 wait=1
  cat /sys/module/dmatest612/parameters/wait
  cat /sys/module/dmatest612/parameters/run
  rmmod dmatest612
done
dmesg > dmesg-after.txt
cp /proc/interrupts irq-after.txt
diff -u dmesg-before.txt dmesg-after.txt > dmesg-delta.txt || true
cat dmesg-delta.txt
if grep -Eiq 'Oops:|BUG:|NULL pointer|Page fault|timeout|WARNING:|failed' dmesg-delta.txt; then exit 10; fi
python3 - <<'INNER'
import re,json,pathlib
before=pathlib.Path('dmesg-before.txt').read_text();last=max(float(x) for x in re.findall(r'^\[\s*([0-9.]+)\]',before,re.M));s='\n'.join(l for l in pathlib.Path('dmesg-after.txt').read_text().splitlines() if (m:=re.match(r'^\[\s*([0-9.]+)\]',l)) and float(m[1])>last)
a=re.findall(r'(dma[0-9]+chan[0-9]+)-copy[0-9]+: summary ([0-9]+) tests, ([0-9]+) failures',s)
assert len({name for name,_,_ in a})==len(a),'duplicate or stale summary';assert len(a)>=9 and {n.split('chan')[0] for n,_,_ in a}=={'dma0','dma1','dma2'},a
assert all(n=='1000' and f=='0' for _,n,f in a),a
r={'result':'PASS','test':'Linux6.12 dmatest memory copy with random offsets and full data verification','controllers':3,'all_available_channels_requested':True,'channels_tested':len(a),'channels':[{'name':n,'tests':int(t),'failures':int(f)} for n,t,f in a],'test_buf_size':32768,'noverify':False,'polled':False}
pathlib.Path('result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
INNER
echo THREE_DMA_CONTROLLERS_VERIFIED
