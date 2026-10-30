#!/bin/bash
set -euo pipefail
D=/home/orangepi/hw-verify-20261027/can
mkdir -p "$D"
cleanup() {
  for name in ${OWNED:-}; do
    ip link set "$name" down || true
    ip link set "$name" type can loopback off || true
  done
}
trap cleanup EXIT
OWNED=""
for name in can0 can1; do
  ip -details -json link show "$name" > "$D/$name-before.json"
  if ip -json link show "$name" | python3 -c 'import json,sys;sys.exit(0 if "UP" in json.load(sys.stdin)[0]["flags"] else 1)'; then
    echo "REFUSE: $name already up; preserve existing interface" >&2
    exit 1
  fi
  OWNED="$OWNED $name"
  ip link set "$name" type can bitrate 1000000 loopback on
  ip link set "$name" up
  timeout 6 candump -L -n 1 "$name,5A0:7FF" > "$D/$name-receive.txt" &
  RECEIVER=$!
  sleep 0.3
  cansend "$name" 5A0#1122334455667788
  wait "$RECEIVER"
  grep -q '5A0#1122334455667788' "$D/$name-receive.txt"
  ip -details -statistics link show "$name" > "$D/$name-result.txt"
  echo "$name CLASSIC_CAN_1MBIT_LOOPBACK_PASS"
done
cleanup
OWNED=""
echo CAN_RETEST_PASS
