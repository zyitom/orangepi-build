#!/bin/bash
set -euo pipefail
P=/home/orangepi/hw-verify-20261027/remaining/rga3
CORE=${RGA3_TEST_CORE:-0}
case "$CORE" in 0|1) ;; *) exit 2;; esac
D=${RGA3_CONCURRENT_OUTPUT_DIR:-$P/concurrent-core$CORE}
mkdir -p "$D/a" "$D/b";chown -R orangepi:orangepi "$D"
dmesg > "$D/dmesg-before.txt";cp /proc/interrupts "$D/irq-before.txt"
pids=()
for worker in a b;do
 runuser -u orangepi -- sh -ec "cd '$D/$worker'; for i in \$(seq 1 50);do timeout 15 '$P/rga3-extended' '$CORE' concurrent; done" > "$D/$worker.log" 2>&1 &
 pids+=("$!")
done
for pid in "${pids[@]}";do wait "$pid";done
cp /proc/interrupts "$D/irq-after.txt";dmesg > "$D/dmesg-after.txt"
diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
sed -n '/^+[^+]/p' "$D/dmesg-delta.txt" > "$D/dmesg-added.txt"
if grep -Eiq 'Oops:|BUG:|WARNING:|Page fault|IOMMU.*\bfault\b|reset failed|timeout|synchronous external abort' "$D/dmesg-added.txt";then echo NEW_KERNEL_FAULT_SEE_DELTA;exit 11;fi
python3 - "$D" "$CORE" <<'INNER'
import json,pathlib,sys
p=pathlib.Path(sys.argv[1]);core=int(sys.argv[2]);r=[]
for n in ['a.log','b.log']:
 c=[json.loads(l) for l in (p/n).read_text().splitlines() if l.startswith('{')]
 assert len(c)==50*18,(n,len(c));r+=c
 for x in c:
  assert x['physical_core']==core,x
  if x['case'] in ['linear-scale-256x192','gradient-linear-scale-256x192','unpadded-process-upscale','padded-roi-upscale','padded-nv12-roi-upscale']:assert x['result']=='REJECTED_UNQUALIFIED_UPSCALE' and x['guard_untouched'],x
  elif x['case']=='partial-fill':assert x['result']=='UNSUPPORTED_CONFIRMED',x
  else:assert x['result']=='PASS',x

def irq(n):return sum(sum(map(int,l.split()[1:9])) for l in (p/n).read_text().splitlines() if 'rga3' in l)
delta=irq('irq-after.txt')-irq('irq-before.txt');assert delta==1200,delta
result={'result':'PASS','physical_core':core,'workers':2,'iterations_each':50,'positive_data_cases_verified':1200,'explicit_upscale_rejections':500,'explicit_fill_rejections':100,'real_hw_jobs':1200,'irq_delta':delta,'scope':f'two concurrent users of the same physical core{core}; no dualcore domain sharing; all enlargement explicitly rejected before hardware after repeated pixel-integrity failures','new_kernel_faults':False}
(p/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
INNER
