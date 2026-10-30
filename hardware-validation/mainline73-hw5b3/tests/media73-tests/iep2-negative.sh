#!/bin/bash
set -euo pipefail
P=/home/orangepi/hw-verify-20261027/iep2
D=/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-media73/iep-negative
mkdir -p "$D"
chown orangepi:orangepi "$D"
dmesg > "$D/dmesg-before.txt"
cp /proc/interrupts "$D/irq-before.txt"
set +e
runuser -u orangepi -- /usr/local/bin/with-mpp env IEP_TEST_I1O1T=1 timeout 20 /home/orangepi/mpp-7916-iso/bin/iep2_test -w 128 -h 96 -c yuv420sp -C yuv420sp -i "$P/input-three.nv12" -o "$D/hardware.nv12" > "$D/processor.log" 2>&1
rc=$?
set -e
dmesg > "$D/dmesg-after.txt"
cp /proc/interrupts "$D/irq-after.txt"
diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
cat "$D/processor.log" "$D/dmesg-delta.txt"
[ "$rc" != 0 ]
[ "$rc" != 124 ]
grep -q 'I1O1T auxiliary-fault workaround is unsupported' "$D/dmesg-delta.txt"
if grep -Eiq 'Oops:|\bBUG:|WARNING:|page fault|IOMMU fault|timeout|reset failed|new jobs blocked|submissions blocked' "$D/dmesg-delta.txt"; then exit 10; fi
python3 - "$D" "$rc" <<'PY'
import pathlib,json,sys
d=pathlib.Path(sys.argv[1])
assert int(sys.argv[2]) not in [0,124]
def irq(file):
 return sum(sum(map(int,l.split()[1:9])) for l in (d/file).read_text().splitlines() if 'fdbb0000.iep' in l)
delta=irq('irq-after.txt')-irq('irq-before.txt');assert delta==0,delta
assert (d/'hardware.nv12').stat().st_size==0
r={'result':'PASS','mode':'I1O1T','behavior':'driver explicitly rejected before fd translation or hardware submission','process_exit_code':int(sys.argv[2]),'iep_irq_delta':delta,'output_bytes':0,'new_kernel_faults':False}
(d/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
PY
echo IEP_UNSUPPORTED_MODE_REJECTION_PASS
