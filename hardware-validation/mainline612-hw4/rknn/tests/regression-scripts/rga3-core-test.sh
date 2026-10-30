#!/bin/bash
set -euo pipefail
/usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh
P=/home/orangepi/hw-verify-20261027/rga3
CORE=${1:?physical core0/1 required}
case "$CORE" in 0) ADDR=fdb60000;; 1) ADDR=fdb70000;; *) exit 2;; esac
D=${RGA3_TEST_OUTPUT_DIR:-$P/core$CORE-v2}
mkdir -p "$D"
chown orangepi:orangepi "$D"
[ "$(uname -v)" = '#13 SMP PREEMPT_RT Thu Oct 29 00:17:29 CST 2026' ]
[ "$(tr -d '\000' </sys/firmware/devicetree/base/rga@$ADDR/compatible)" = rockchip,rga3_core$CORE ]
uname -a > "$D/uname.txt"
cat /proc/sys/kernel/random/boot_id > "$D/boot-id.txt"
dmesg > "$D/dmesg-before.txt"
if grep -Eiq 'Oops:|BUG:|WARNING:|Page fault|synchronous external abort' "$D/dmesg-before.txt"; then exit 9; fi
capture() {
 dmesg > "$D/dmesg-after.txt"
 cp /proc/interrupts "$D/irq-after.txt"
 diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
 cat /sys/kernel/debug/clk/clk_summary > "$D/clocks-after.txt"
}
trap capture EXIT
if [ ! -d /sys/module/rga3 ]; then
 timeout 20 insmod "$P/rga3-trial.ko"
fi
[ -L /sys/bus/platform/devices/$ADDR.rga/driver ]
chgrp video /dev/rga
chmod 0660 /dev/rga
cp /proc/interrupts "$D/irq-before.txt"
runuser -u orangepi -- timeout 20 /usr/local/bin/with-rga /home/orangepi/rga1106-iso/rga3-copy-rotate "$CORE" > "$D/compute.log" 2>&1
capture
trap - EXIT
cat "$D/compute.log"
cat "$D/dmesg-delta.txt"
if grep -Eiq 'Oops:|BUG:|WARNING:|Page fault|timeout|reset failed|DMA.*error|IOMMU intr fault|synchronous external abort' "$D/dmesg-delta.txt"; then exit 10; fi
python3 - "$D" "$CORE" <<'PY'
import pathlib,json,sys
d=pathlib.Path(sys.argv[1]);core=int(sys.argv[2]);entries=[]
for line in (d/'compute.log').read_text().splitlines():
 if line.startswith('{'):
  try:entries.append(json.loads(line))
  except ValueError:pass
assert len(entries)==1,entries
r=entries[0];assert r['result']=='PASS' and r['physical_core']==core,r
assert r['copy_irq_delta']>0 and r['rotate_irq_delta']>0,r
clock=None
for line in (d/'clocks-after.txt').read_text().splitlines():
 fields=line.split()
 if fields and fields[0]==f'clk_rga3_{core}_core':clock=int(fields[4])
assert clock and clock<=200000000,clock
r.update(kernel=(d/'uname.txt').read_text().strip(),boot_id=(d/'boot-id.txt').read_text().strip(),actual_core_clock_hz=clock,normal_user=True,new_kernel_faults=False,scope='one physical core per diagnostic boot, native IOMMU provider; no simultaneous dualcore scheduling or additional import/format qualification')
(d/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
PY
echo RGA3_PHYSICAL_CORE_COPY_ROTATE_PASS
