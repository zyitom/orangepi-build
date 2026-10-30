#!/bin/bash
set -euo pipefail
/usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh
P=/home/orangepi/hw-verify-20261027
D=${FINAL_TEST_OUTPUT_DIR:-$P/hevc-main10/final-combined}
mkdir -p "$D"
exec > >(tee "$D/run.log") 2>&1
uname -a; cat /proc/sys/kernel/random/boot_id
systemctl is-active rk3588-extra-hw4.service rk3588-mpp-hw4.service rk3588-rga3-hw4.service
[ "$(cat /sys/class/thermal/thermal_zone4/policy)" = step_wise ]
[ "$(cat /sys/class/thermal/thermal_zone4/trip_point_1_temp)" = 75000 ]
grep '^rockchip_vdec7 ' /proc/modules
cat /proc/cmdline
readlink /boot/Image; readlink /boot/dtb; readlink /boot/uInitrd
dmesg > "$D/dmesg-before.txt"
if grep -Eiq 'Oops:|BUG:|NULL pointer|synchronous external abort|Page fault|WARNING:' "$D/dmesg-before.txt"; then exit 9; fi
cp /proc/interrupts "$D/irq-before.txt"
# Bound CPU load; all children finish before the script returns.
taskset -c 0-7 stress-ng --cpu 8 --cpu-method all --verify --timeout 15s --metrics-brief > "$D/cpu-stress.log" 2>&1 &
STRESS=$!
taskset -c 0-7 cyclictest -m -a4 --mainaffinity=0 -p95 -i1000 -D20 -q > "$D/cyclictest-combined.log" 2>&1 &
RT=$!
trap 'wait "$STRESS" "$RT" 2>/dev/null || true' EXIT
runuser -u orangepi -- env GPU_PROBE_OUTPUT_DIR="$P/gpu-mpp-boot" timeout 30 /usr/local/bin/with-panthor /usr/bin/python3 "$P/gpu-render-probe.py" > "$D/gpu.log" 2>&1
runuser -u orangepi -- /usr/local/bin/with-rknn timeout 45 /home/orangepi/rknn250-iso/tests/c-src/rknn_api_test /home/orangepi/rknn250-iso/tests/assets/rknn_api_test_rk3588.rknn /home/orangepi/rknn250-iso/tests/assets/input_f32.bin /home/orangepi/rknn250-iso/tests/assets/ref_out_f32.bin --repeat 30 --core 0 > "$D/npu-three-core.log" 2>&1
timeout 30 python3 "$P/crypto-test.py" > "$D/crypto.log" 2>&1
for codec in h264 hevc; do
 MPP_ENCODE_OUTPUT_DIR="$D/encode-$codec" bash "/home/orangepi/rknn250-iso/tests/regression-scripts/encode-test-iso.sh" "$codec" > "$D/encode-$codec.log" 2>&1
 tail -n 1 "$D/encode-$codec.log"
done
JPEG_TEST_OUTPUT_DIR="$D/jpeg" bash "/home/orangepi/rknn250-iso/tests/regression-scripts/jpeg-decode-test.sh" > "$D/jpeg-decode.log" 2>&1
tail -n 1 "$D/jpeg-decode.log"
RGA3_TEST_OUTPUT_DIR="$D/rga3" bash "/home/orangepi/rknn250-iso/tests/regression-scripts/rga3-core-test.sh" 0 > "$D/rga3.log" 2>&1
tail -n 1 "$D/rga3.log"
IEP_TEST_OUTPUT_DIR="$D/iep2" bash "/home/orangepi/rknn250-iso/tests/regression-scripts/iep2-test.sh" > "$D/iep2.log" 2>&1
tail -n 1 "$D/iep2.log"
wait "$STRESS"; wait "$RT"
cat "$D/cpu-stress.log"; cat "$D/cyclictest-combined.log"
grep -E 'PROBE_RESULT|PROBE_EXIT' "$D/gpu.log"
tail -n 1 "$D/npu-three-core.log"; tail -n 1 "$D/crypto.log"
# Check a real decode again after the restart, as the normal video-group user.
runuser -u orangepi -- /usr/local/bin/with-v4l2-request timeout 30 /home/orangepi/v4l2-request-iso/bin/gst-launch-1.0 -q -e filesrc location="$P/codec-assets/av1.ivf" ! ivfparse ! av1parse ! v4l2slav1dec ! videoconvert ! video/x-raw,format=I420 ! filesink location=/home/orangepi/av1-final-user.i420
cmp /home/orangepi/av1-final-user.i420 "$P/codec-assets/av1-cpu.i420"
echo NORMAL_USER_AV1_EXACT_PIXELS_PASS
runuser -u orangepi -- /usr/local/bin/with-v4l2-request timeout 30 /home/orangepi/v4l2-request-iso/bin/gst-launch-1.0 -q -e filesrc location="$P/codec-assets/hevc-inter-bframes.h265" ! h265parse ! v4l2slh265dec ! videoconvert ! video/x-raw,format=I420 ! filesink location=/home/orangepi/hevc-final-user.i420
cmp /home/orangepi/hevc-final-user.i420 "$P/codec-assets/hevc-inter-bframes-cpu.i420"
echo NORMAL_USER_HEVC_30_FRAMES_EXACT_PIXELS_PASS
runuser -u orangepi -- python3 "$P/rps-controls-probe.py" > "$D/rps-controls.log"
runuser -u orangepi -- mkdir -p "$P/vulkan-final-boot"
runuser -u orangepi -- sh -c "cd '$P/vulkan-final-boot' && timeout 30 /usr/local/bin/with-panvk '$P/vulkan-compute/vulkan-compute' '$P/vulkan-compute/compute.spv'" > "$D/vulkan.log" 2>&1
tail -n 1 "$D/vulkan.log"
python3 - "$D" <<'PY'
import pathlib,sys,json,math,collections
D=pathlib.Path(sys.argv[1]);p=pathlib.Path('/sys/class/misc/hw_random/rng_current');assert p.read_text().strip()=='rk3588-rng'
with open('/dev/hwrng','rb',buffering=0) as f:b=f.read(65536)
assert len(b)==65536 and len(set(b))==256
D.joinpath('rng.bin').write_bytes(b)
r={'rng_bytes':len(b),'rng_provider':p.read_text().strip(),'thermal_millicelsius':{(z/'type').read_text().strip():int((z/'temp').read_text()) for z in pathlib.Path('/sys/class/thermal').glob('thermal_zone*')}}
D.joinpath('sensors.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
PY
dmesg > "$D/dmesg-after.txt"
cp /proc/interrupts "$D/irq-after.txt"
diff "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
if grep -Eiq 'Oops:|BUG:|NULL pointer|synchronous external abort|Page fault|timeout|WARNING:|DMA Error' "$D/dmesg-delta.txt"; then cat "$D/dmesg-delta.txt"; exit 11; fi
sha256sum /boot/vmlinuz-6.12.114 /boot/uInitrd-6.12.114 /boot/dtb-6.12.114/rockchip/rk3588s-orangepi-5.dtb /boot/orangepiEnv.txt | tee "$D/baseline-sha256.txt"
HEVC_MAIN10_OUTPUT_DIR="$D/hevc-main10" bash "/home/orangepi/rknn250-iso/tests/regression-scripts/hevc-main10-test.sh" > "$D/hevc-main10.log" 2>&1
tail -n 1 "$D/hevc-main10.log"
echo FINAL_BOOT_MAIN10_IEP2_RGA3_MPP_GPU_NPU_COMBINED_ACCEPTANCE_PASS
