#!/bin/bash
set -uo pipefail
P=/home/orangepi/hw-verify-20261027/mpp-encoder0
CODEC=${1:?codec h264/hevc}
CORE=${MPP_ENCODER_CORE:-0}
case "$CORE" in 0) IRQ_NAME=fdbd0000.rkvenc-core;; 1) IRQ_NAME=fdbe0000.rkvenc-core;; *) exit 2;; esac
if [ "$CODEC" = h264 ]; then TYPE=7; else [ "$CODEC" = hevc ] || exit 2; TYPE=16777220; fi
D=${MPP_ENCODE_OUTPUT_DIR:-$P/encode-$CODEC-limited}
install -d -o orangepi -g orangepi "$D"
uname -a > "$D/uname.txt"
cat /proc/sys/kernel/random/boot_id > "$D/boot-id.txt"
dmesg > "$D/dmesg-before.txt"
cp /proc/interrupts "$D/irq-before.txt"
cat /sys/kernel/debug/clk/clk_summary > "$D/clocks-before.txt"
runuser -u orangepi -- "$P/with-mpp" env mpp_log_mode=3 timeout 30 /home/orangepi/mpp-native-iso/bin/mpi_enc_test -i "$P/input-128x96-3f.nv12" -o "$D/hardware.$CODEC" -w 128 -h 96 -f 0 -t "$TYPE" -n 3 -rc 2 -qc 10:10:10:10:10 > "$D/encoder.log" 2>&1
rc=$?
dmesg > "$D/dmesg-after.txt"
cp /proc/interrupts "$D/irq-after.txt"
cat /sys/kernel/debug/clk/clk_summary > "$D/clocks-after.txt"
cat /sys/kernel/debug/regulator/regulator_summary > "$D/regulators-after.txt"
diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
cat "$D/encoder.log"
cat "$D/dmesg-delta.txt"
[ "$rc" = 0 ] || exit "$rc"
if grep -Eiq 'Oops:|BUG:|NULL pointer|Page fault|timeout|WARNING:|power-on failed|submissions blocked' "$D/dmesg-delta.txt"; then exit 11; fi
[ -s "$D/hardware.$CODEC" ] || exit 12
ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,width,height -show_entries frame=pict_type -of json "$D/hardware.$CODEC" > "$D/stream.json"
ffmpeg -hide_banner -v error -y -hwaccel none -c:v "$CODEC" -i "$D/hardware.$CODEC" -an -frames:v 3 -c:v rawvideo -pix_fmt yuv420p -f rawvideo "$D/decoded.i420" || exit 13
python3 - "$D" "$CODEC" "$CORE" "$IRQ_NAME" <<'INNER'
import pathlib,sys,json,hashlib,math
D=pathlib.Path(sys.argv[1]);codec=sys.argv[2];P=D.parent
x=(D/'decoded.i420').read_bytes();y=pathlib.Path('/home/orangepi/hw-verify-20261027/codec-assets/input-128x96-3f.i420').read_bytes();assert len(x)==len(y)==55296,(len(x),len(y))
planes=[]
for frame in range(3):
 off=frame*18432
 for name,delta,size in [('Y',0,12288),('Cb',12288,3072),('Cr',15360,3072)]:
  a=x[off+delta:off+delta+size];b=y[off+delta:off+delta+size];mse=sum((a-b)**2 for a,b in zip(a,b))/size
  planes.append({'frame':frame,'plane':name,'mse':mse,'psnr_db':10*math.log10(255**2/mse) if mse else None})
  assert mse<=25,planes[-1]
def irq(path):
 return sum(sum(map(int,l.split()[1:9])) for l in path.read_text().splitlines() if sys.argv[4] in l)
delta=irq(D/'irq-after.txt')-irq(D/'irq-before.txt');assert delta>=3,delta
info=json.loads((D/'stream.json').read_text());assert len(info['frames'])==3,info
r={'result':'PASS','codec':codec,'frames':3,'width':128,'height':96,'input':'NV12; CPU reference original I420','qp':10,'quality_criterion':'Each frame and each Y/Cb/Cr plane MSE<=25, declared before first encode; lossy encoding','planes':planes,'encoder_irq_delta':delta,'encoded_bytes':(D/('hardware.'+codec)).stat().st_size,'bitstream_sha256':hashlib.sha256((D/('hardware.'+codec)).read_bytes()).hexdigest(),'frame_types':[f['pict_type'] for f in info['frames']],'normal_user':True,'core':int(sys.argv[3]),'new_kernel_faults':False}
(D/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
INNER
[ "$?" = 0 ] || exit 14
echo MPP_ENCODER_HARDWARE_ACCEPTANCE_PASS
