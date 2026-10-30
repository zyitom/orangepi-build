#!/bin/bash
set -euo pipefail
D=/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-hw5b3-internal/can-classic
mkdir -p "$D"
OWNED=""
cleanup(){ for n in $OWNED; do ip link set "$n" down || true; ip link set "$n" type can bitrate 1000000 fd off loopback off berr-reporting off || true;done; }
trap cleanup EXIT
for n in can0 can1; do
 ip -j -d -s link show "$n" > "$D/$n-before.json"
 ip -j link show "$n" | python3 -c 'import json,sys;assert "UP" not in json.load(sys.stdin)[0]["flags"]'
 OWNED="$OWNED $n"
 ip link set "$n" type can bitrate 1000000 fd off loopback on berr-reporting on
 ip link set "$n" up
 cp /proc/interrupts "$D/$n-irq-before.txt"
 python3 /home/orangepi/all-drivers-tests/resume-current-model-20261029-121920-hw5b3-internal/can-classic-probe.py "$n" "$D/$n-packets.json"
 cp /proc/interrupts "$D/$n-irq-after.txt"
 ip -j -d -s link show "$n" > "$D/$n-after.json"
 python3 - "$D/$n-after.json" <<'INNER'
import json,sys
j=json.load(open(sys.argv[1]))[0]['linkinfo']['info_data'];assert j['state']=='ERROR-ACTIVE' and j['berr_counter']=={'tx':0,'rx':0},j
INNER
 ip link set "$n" down
 ip link set "$n" type can bitrate 1000000 fd off loopback off berr-reporting off
done
cleanup;OWNED=""
echo BOTH_CLASSIC_CAN_HW_RX_PASS
