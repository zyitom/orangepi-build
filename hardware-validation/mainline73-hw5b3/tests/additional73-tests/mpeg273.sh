#!/bin/bash
set -uo pipefail
P=/home/orangepi/hw-verify-20261027
D=/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-codec73-mpeg2
mkdir -p "$D"
uname -a > "$D/uname.txt"; cat /proc/sys/kernel/random/boot_id > "$D/boot-id.txt"
dmesg > "$D/dmesg-before.txt"
grep -E 'fdb50000|fdb50800|h264' /proc/interrupts > "$D/irq-before.txt" || true
GST_DEBUG='v4l2*:5' /usr/local/bin/with-v4l2-crop timeout 30 /home/orangepi/v4l2-request-iso/bin/gst-launch-1.0 -e \
  filesrc location="$P/codec-assets/mpeg2.m2v" ! mpegvideoparse ! v4l2slmpeg2dec ! videoconvert ! video/x-raw,format=I420 ! filesink location="$D/hardware.i420" > "$D/pipeline.log" 2>&1
rc=$?
dmesg > "$D/dmesg-after.txt"
grep -E 'fdb50000|fdb50800|h264' /proc/interrupts > "$D/irq-after.txt" || true
diff "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
cat "$D/dmesg-delta.txt"
diff "$D/irq-before.txt" "$D/irq-after.txt" || true
tail -n 20 "$D/pipeline.log"
[ "$rc" = 0 ] || exit "$rc"
if grep -Eiq 'Oops:|\bBUG:|NULL pointer|synchronous external abort|Page fault|timeout|WARNING:' "$D/dmesg-delta.txt"; then exit 11; fi
python3 - "$D/hardware.i420" "$P/codec-assets/mpeg2-cpu.i420" "$D/result.json" <<'PY'
import sys,json,hashlib
x=open(sys.argv[1],'rb').read();y=open(sys.argv[2],'rb').read();assert len(x)==len(y)==55296,(len(x),len(y))
d=[abs(a-b) for a,b in zip(x,y)];r={'codec':'MPEG2','frames':3,'width':128,'height':96,'format':'I420','bytes':len(x),'max_abs_difference':max(d),'mean_abs_difference':sum(d)/len(d),'hardware_sha256':hashlib.sha256(x).hexdigest(),'cpu_sha256':hashlib.sha256(y).hexdigest()};print(json.dumps(r));assert max(d)<=1,r;r['result']='PASS';open(sys.argv[3],'w').write(json.dumps(r,indent=2)+'\n')
PY
[ "$?" = 0 ] || exit 12
echo MPEG2_HARDWARE_DECODE_PASS
