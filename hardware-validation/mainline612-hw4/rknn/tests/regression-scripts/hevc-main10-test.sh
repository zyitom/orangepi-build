#!/bin/bash
set -euo pipefail
/usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh
P=/home/orangepi/hw-verify-20261027
D=${HEVC_MAIN10_OUTPUT_DIR:-$P/hevc-main10/test}
A=$P/hevc-main10/assets
mkdir -p "$D"
chown orangepi:orangepi "$D"
[ -L /sys/bus/platform/devices/fdc38100.video-codec/driver ]
uname -a > "$D/uname.txt"
cat /proc/sys/kernel/random/boot_id > "$D/boot-id.txt"
dmesg > "$D/dmesg-before.txt"
cp /proc/interrupts "$D/irq-before.txt"
capture() {
 dmesg > "$D/dmesg-after.txt"
 cp /proc/interrupts "$D/irq-after.txt"
 diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
}
trap capture EXIT
runuser -u orangepi -- /usr/local/bin/with-v4l2-request env GST_REGISTRY_1_0="$D/registry.bin" GST_DEBUG='v4l2*:5' \
 timeout 40 /home/orangepi/v4l2-request-iso/bin/gst-launch-1.0 -e \
 filesrc location="$A/main10.h265" ! h265parse ! v4l2slh265dec ! \
 videoconvert dither=none ! video/x-raw,format=I420_10LE ! filesink location="$D/hardware.i420-10le" > "$D/pipeline.log" 2>&1
capture
trap - EXIT
tail -n 12 "$D/pipeline.log"
cat "$D/dmesg-delta.txt"
if grep -Eiq 'Oops:|BUG:|WARNING:|Page fault|timeout|reset failed|synchronous external abort' "$D/dmesg-delta.txt"; then exit 11; fi
python3 - "$D" "$A" <<'PY'
import array,hashlib,json,pathlib,sys
d,a=map(pathlib.Path,sys.argv[1:]);x=(d/'hardware.i420-10le').read_bytes();y=(a/'cpu.i420-10le').read_bytes()
assert len(x)==len(y)==442368,(len(x),len(y))
assert x==y,'Hardware must preserve all ten bits, including the low two'
w=array.array('H',x)
if sys.byteorder!='little':w.byteswap()
assert max(w)>255 and max(w)<=1023 and any(v&3 for v in w)
def irq(name):
 return sum(sum(map(int,l.split()[1:9])) for l in (d/name).read_text().splitlines() if 'fdc38100.video-codec' in l)
delta=irq('irq-after.txt')-irq('irq-before.txt');assert delta==12,delta
r={'result':'PASS','codec':'HEVC Main10','physical_core':0,'frames':12,'width':128,'height':96,'format':'I420_10LE','bytes':len(x),'samples':len(w),'contains_I_P_B':True,'comparison':'all 16-bit stored samples byte-exact CPU decode; low two sample bits exercised','irq_delta':delta,'sha256':hashlib.sha256(x).hexdigest(),'normal_user':True,'boot_id':(d/'boot-id.txt').read_text().strip(),'new_kernel_faults':False,'scope':'core0, small 4:2:0 10-bit fixture; no 4:2:2, high-resolution, throughput or core1 Main10 qualification'}
(d/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
PY
echo HEVC_MAIN10_12_IPB_FRAMES_ALL_BITS_EXACT_PASS
