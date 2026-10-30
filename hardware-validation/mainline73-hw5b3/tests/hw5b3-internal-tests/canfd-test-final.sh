#!/bin/bash
set -euo pipefail
D=/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-hw5b3-internal/can-fd
mkdir -p "$D"
OWNED=""
cleanup() {
  for n in $OWNED; do
    ip link set "$n" down || true
    ip link set "$n" type can bitrate 1000000 fd off loopback off berr-reporting off || true
  done
}
trap cleanup EXIT
uname -a | tee "$D/uname.txt"
cat /proc/sys/kernel/random/boot_id | tee "$D/boot-id.txt"
dmesg > "$D/dmesg-before.txt"
grep -E 'fea60000|fea70000' /proc/interrupts > "$D/irq-before.txt" || true
for n in can0 can1; do
  [ "$(basename "$(readlink /sys/class/net/$n/device/driver/module)")" = rockchip_canfd_3588 ]
  ip -d -j -s link show "$n" > "$D/$n-before.json"
  ip -j link show "$n" | python3 -c 'import json,sys; assert "UP" not in json.load(sys.stdin)[0]["flags"]'
  OWNED="$OWNED $n"
  ip link set "$n" type can bitrate 500000 dbitrate 3000000 fd on loopback on berr-reporting on
  ip link set "$n" up
  grep -iE "can|fea60000|fea70000" /proc/interrupts > "$D/$n-irq-up-before.txt"
  timeout 15 python3 /home/orangepi/hw-verify-20261027/canfd-packet-probe.py "$n" "$D/$n-packets.json"
  ip -d -j -s link show "$n" > "$D/$n-after.json"
  python3 - "$D/$n-after.json" <<'PY'
import sys,json
v=json.load(open(sys.argv[1]))[0];data=v['linkinfo']['info_data'];print(json.dumps(data));assert data['state']=='ERROR-ACTIVE';assert data['berr_counter']=={'tx':0,'rx':0}
PY
  grep -iE "can|fea60000|fea70000" /proc/interrupts > "$D/$n-irq-up-after.txt"
  ip link set "$n" down
  ip link set "$n" type can bitrate 1000000 fd off loopback off berr-reporting off
  echo "$n CANFD_BRS_64BYTE_INTERNAL_LOOPBACK_PASS"
done
grep -E 'fea60000|fea70000' /proc/interrupts > "$D/irq-after.txt" || true
diff "$D/irq-before.txt" "$D/irq-after.txt" || true
dmesg > "$D/dmesg-after.txt"
diff "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
cat "$D/dmesg-delta.txt"
if grep -Eiq 'Oops:|BUG:|NULL pointer|synchronous external abort|Page fault|timeout|bus.off' "$D/dmesg-delta.txt"; then exit 11; fi
cleanup; OWNED=""
echo CANFD_RK3588_INTERNAL_PASS
