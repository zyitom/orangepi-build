#!/bin/bash
set -euo pipefail
P=/home/orangepi/hw-verify-20261027
D=$P/hevc-core1/test
mkdir -p "$D"
chown orangepi:orangepi "$D"
uname -a > "$D/uname.txt"
cat /proc/sys/kernel/random/boot_id > "$D/boot-id.txt"
[ -L /sys/bus/platform/devices/fdc48100.video-codec/driver ]
[ ! -L /sys/bus/platform/devices/fdc38100.video-codec/driver ]
systemctl is-active rk3588-extra-hw4.service rk3588-mpp-hw4.service
dmesg > "$D/dmesg-before.txt"
if grep -Eiq 'Oops:|BUG:|WARNING:|Page fault|synchronous external abort' "$D/dmesg-before.txt"; then exit 9; fi
cp /proc/interrupts "$D/irq-before.txt"
runuser -u orangepi -- env GST_REGISTRY="$D/registry.bin" /usr/local/bin/with-v4l2-request timeout 30 /home/orangepi/v4l2-request-iso/bin/gst-launch-1.0 -q -e filesrc location="$P/codec-assets/hevc-inter-bframes.h265" ! h265parse ! v4l2slh265dec ! videoconvert ! video/x-raw,format=I420 ! filesink location="$D/hardware.i420" > "$D/pipeline.log" 2>&1
cmp "$D/hardware.i420" "$P/codec-assets/hevc-inter-bframes-cpu.i420"
cp /proc/interrupts "$D/irq-after.txt"
cat /sys/kernel/debug/clk/clk_summary > "$D/clocks.txt"
dmesg > "$D/dmesg-after.txt"
diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
if grep -Eiq 'Oops:|BUG:|WARNING:|Page fault|timeout|synchronous external abort' "$D/dmesg-delta.txt"; then cat "$D/dmesg-delta.txt"; exit 10; fi
python3 - "$D" <<'PY'
import pathlib,json,hashlib,sys
d=pathlib.Path(sys.argv[1]);b=(d/'hardware.i420').read_bytes();assert len(b)==552960
def irq(file,addr):
 return sum(sum(map(int,l.split()[1:9])) for l in (d/file).read_text().splitlines() if addr+'.video-codec' in l)
delta=irq('irq-after.txt','fdc48100')-irq('irq-before.txt','fdc48100');assert delta==30,delta
old=irq('irq-after.txt','fdc38100')-irq('irq-before.txt','fdc38100');assert old==0,old
r={'result':'PASS','core':1,'physical_device':'fdc48100.video-codec','codec':'HEVC/H265 8bit','frames':30,'frame_types':'I/P/B fixture','width':128,'height':96,'output_bytes':len(b),'comparison':'byte-exact CPU reference','sha256':hashlib.sha256(b).hexdigest(),'decoder_irq_delta':delta,'core0_irq_delta':old,'normal_user':True,'kernel':(d/'uname.txt').read_text().strip(),'boot_id':(d/'boot-id.txt').read_text().strip(),'scope':'core1 independently, native multi-core guard retained; not simultaneous dualcore qualification','new_kernel_faults':False}
(d/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
PY
echo HEVC_CORE1_30_FRAMES_BYTE_EXACT_PASS
