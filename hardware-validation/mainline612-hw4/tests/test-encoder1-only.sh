#!/bin/bash
set -euo pipefail
P=/home/orangepi/hw-verify-20261027/mpp-encoder0
D=$P/encoder1-probe
mkdir -p "$D"
uname -a > "$D/uname.txt"
cat /proc/sys/kernel/random/boot_id > "$D/boot-id.txt"
[ "$(readlink /boot/dtb)" = dtb-6.12.114-hw4-mpp-encoder1-only ]
[ ! -L /sys/bus/platform/devices/fdbd0000.rkvenc-core/driver ]
[ "$(cat /sys/class/thermal/thermal_zone4/trip_point_0_temp)" = 115000 ]
[ "$(cat /sys/class/thermal/thermal_zone4/trip_point_1_temp)" = 75000 ]
printf 'step_wise\n' > /sys/class/thermal/thermal_zone4/policy
dmesg > "$D/dmesg-before.txt"
timeout 20 insmod "$P/rk_vcodec-opp-statistics.ko"
dmesg > "$D/dmesg-after.txt"
diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
cat "$D/dmesg-delta.txt"
if grep -Eiq 'Oops:|BUG:|NULL pointer|Page fault|timeout|WARNING:' "$D/dmesg-delta.txt"; then exit 10; fi
[ -L /sys/bus/platform/devices/fdbe0000.rkvenc-core/driver ]
[ ! -L /sys/bus/platform/devices/fdbd0000.rkvenc-core/driver ]
[ "$(cat /sys/class/devfreq/fdbe0000.rkvenc-core/cur_freq)" = 200000000 ]
for codec in h264 hevc; do
    MPP_ENCODER_CORE=1 MPP_ENCODE_OUTPUT_DIR="$P/encode-$codec-core1" bash "$P/encode-test-iso.sh" "$codec" > "$D/encode-$codec.log" 2>&1
    tail -n 2 "$D/encode-$codec.log"
done
echo ENCODER_CORE1_INDEPENDENT_H264_HEVC_PASS
