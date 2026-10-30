#!/bin/bash
set -euo pipefail
/usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh
P=/home/orangepi/hw-verify-20261027/mpp-jpegdec
D=${JPEG_TEST_OUTPUT_DIR:-$P/test-v2}
mkdir -p "$D"
chown orangepi:orangepi "$D"
[ "$(uname -v)" = '#12 SMP PREEMPT_RT Wed Oct 28 23:13:03 CST 2026' ]
[ "$(tr -d '\000' </sys/firmware/devicetree/base/jpegd@fdb90000/compatible)" = rockchip,rkv-jpeg-decoder-v1 ]
uname -a > "$D/uname.txt"
cat /proc/sys/kernel/random/boot_id > "$D/boot-id.txt"
dmesg > "$D/dmesg-before.txt"
printf 'step_wise\n' > /sys/class/thermal/thermal_zone4/policy
if [ ! -d /sys/module/rk_vcodec ]; then
 timeout 20 insmod "$P/rk_vcodec-trial.ko"
fi
[ -L /sys/bus/platform/devices/fdb90000.jpegd/driver ]
[ -L /sys/bus/platform/devices/fdbd0000.rkvenc-core/driver ]
cp /proc/interrupts "$D/irq-before.txt"
# Decode the same compressed JPEG with a CPU decoder. Preserve native full-range
# JPEG samples, then explicitly interleave chroma; no color range conversion.
ffmpeg -hide_banner -v error -y -hwaccel none -c:v mjpeg -i "$P/input.jpg" -frames:v 1 -pix_fmt yuvj420p -f rawvideo "$D/cpu.i420"
python3 - "$D" "$P/input.jpg" <<'PY'
import pathlib,sys
d=pathlib.Path(sys.argv[1]);b=(d/'cpu.i420').read_bytes();assert len(b)==18432
y=b[:12288];u=b[12288:15360];v=b[15360:]
(d/'cpu.nv12').write_bytes(y+bytes(x for pair in zip(u,v) for x in pair))
PY
for trial in 1 2 3; do
 runuser -u orangepi -- /usr/local/bin/with-mpp timeout 30 /home/orangepi/mpp-native-iso/bin/mpi_dec_test -i "$P/input.jpg" -o "$D/hardware-$trial.nv12" -w 128 -h 96 -t 8 -f 0 -n 1 > "$D/decoder-$trial.log" 2>&1
 # Include a real autosuspend/resume interval before the second submission.
 if [ "$trial" = 1 ]; then
  sleep 3
  cat /sys/bus/platform/devices/fdb90000.jpegd/power/runtime_status > "$D/runtime-after-idle.txt"
  [ "$(cat "$D/runtime-after-idle.txt")" = suspended ]
 fi
done
cp /proc/interrupts "$D/irq-after.txt"
cat /sys/kernel/debug/clk/clk_summary > "$D/clocks-after.txt"
dmesg > "$D/dmesg-after.txt"
diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
cat "$D/dmesg-delta.txt"
if grep -Eiq 'Oops:|BUG:|NULL pointer|Page fault|timeout|WARNING:|reset failed|submissions blocked' "$D/dmesg-delta.txt"; then exit 10; fi
python3 - "$D" "$P/input.jpg" <<'PY'
import pathlib,json,sys,hashlib
d=pathlib.Path(sys.argv[1]);reference=(d/'cpu.nv12').read_bytes();comparisons=[]
for trial in [1,2,3]:
 b=(d/f'hardware-{trial}.nv12').read_bytes();assert len(b)==len(reference)==18432,(trial,len(b))
 for name,start,stride in [('Y',0,1),('Cb',12288,2),('Cr',12289,2)]:
  stop=12288 if name=='Y' else 18432
  errors=[abs(a-c) for a,c in zip(b[start:stop:stride],reference[start:stop:stride])]
  maximum=max(errors);mse=sum(x*x for x in errors)/len(errors)
  comparisons.append({'trial':trial,'plane':name,'maximum_absolute_error':maximum,'mse':mse})
  assert maximum<=2 and mse<=1,comparisons[-1]
def irq(file):
 return sum(sum(map(int,l.split()[1:9])) for l in (d/file).read_text().splitlines() if 'fdb90000.jpegd' in l)
delta=irq('irq-after.txt')-irq('irq-before.txt');assert delta==3,delta
r={'result':'PASS','hardware':'dedicated JPEG decoder fdb90000, separate from Hantro JPEG encoder','input':'128x96 8bit JPEG420, existing Hantro quadrant fixture','frames':3,'criterion':'predeclared max absolute error<=2 and per-plane MSE<=1, native full-range samples; independent CPU decoder','comparisons':comparisons,'jpeg_decoder_irq_delta':delta,'normal_user':True,'runtime_autosuspend_resume_interval_seconds':3,'runtime_status_before_second_decode':(d/'runtime-after-idle.txt').read_text().strip(),'new_kernel_faults':False,'input_sha256':hashlib.sha256(pathlib.Path(sys.argv[2]).read_bytes()).hexdigest()}
(d/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
PY
echo DEDICATED_JPEG_DECODER_ACCEPTANCE_PASS
