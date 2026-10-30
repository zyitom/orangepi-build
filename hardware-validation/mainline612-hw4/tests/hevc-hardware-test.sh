#!/bin/bash
set -uo pipefail
P=/home/orangepi/hw-verify-20261027
D=${HEVC_TEST_OUTPUT_DIR:-$P/hevc-vdpu381}
mkdir -p "$D"
uname -a > "$D/uname.txt"
cat /proc/sys/kernel/random/boot_id > "$D/boot-id.txt"
dmesg > "$D/dmesg-before.txt"
grep -E 'fdc38100|fdc38700' /proc/interrupts > "$D/irq-before.txt" || true
/usr/local/bin/with-v4l2-request env GST_REGISTRY_1_0="$D/registry.bin" GST_DEBUG='v4l2*:5' \
  timeout 45 /home/orangepi/v4l2-request-iso/bin/gst-launch-1.0 -e \
  filesrc location="$P/codec-assets/hevc-inter-bframes.h265" ! h265parse ! v4l2slh265dec ! \
  videoconvert ! video/x-raw,format=I420 ! filesink location="$D/hardware.i420" \
  > "$D/pipeline.log" 2>&1
rc=$?
dmesg > "$D/dmesg-after.txt"
grep -E 'fdc38100|fdc38700' /proc/interrupts > "$D/irq-after.txt" || true
diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
cat "$D/dmesg-delta.txt"
diff "$D/irq-before.txt" "$D/irq-after.txt" || true
tail -n 15 "$D/pipeline.log"
[ "$rc" = 0 ] || exit "$rc"
if grep -Eiq 'Oops:|BUG:|NULL pointer|Page fault|timeout|WARNING:' "$D/dmesg-delta.txt"; then exit 11; fi
python3 - "$D/hardware.i420" "$P/codec-assets/hevc-inter-bframes-cpu.i420" "$D/result.json" <<'PY'
import sys,json,hashlib
x=open(sys.argv[1],'rb').read();y=open(sys.argv[2],'rb').read()
assert len(x)==len(y)==552960,(len(x),len(y))
d=[abs(a-b) for a,b in zip(x,y)]
r={'codec':'HEVC','frames':30,'width':128,'height':96,'format':'I420','bytes':len(x),
   'contains_inter_and_b_frames':True,'max_abs_difference':max(d),'mean_abs_difference':sum(d)/len(d),
   'hardware_sha256':hashlib.sha256(x).hexdigest(),'cpu_sha256':hashlib.sha256(y).hexdigest()}
print(json.dumps(r));assert x==y,r
r['result']='PASS';open(sys.argv[3],'w').write(json.dumps(r,indent=2)+'\n')
PY
[ "$?" = 0 ] || exit 12
echo HEVC_VDPU381_HARDWARE_DECODE_PASS
