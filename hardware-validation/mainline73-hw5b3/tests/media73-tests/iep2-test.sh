#!/bin/bash
set -euo pipefail
/usr/local/lib/rk3588-hw5b3/matches.py
P=/home/orangepi/hw-verify-20261027/iep2
D=${IEP_TEST_OUTPUT_DIR:-$P/test}
mkdir -p "$D"
chown orangepi:orangepi "$D"
[ "$(uname -v)" = '#3 SMP PREEMPT_RT Thu Oct 29 12:27:57 CST 2026' ]
[ "$(tr -d '\000' </sys/firmware/devicetree/base/iep@fdbb0000/compatible)" = rockchip,iep-v2 ]
uname -a > "$D/uname.txt"
cat /proc/sys/kernel/random/boot_id > "$D/boot-id.txt"
dmesg > "$D/dmesg-before.txt"
if grep -Eiq 'Oops:|\bBUG:|WARNING:|Page fault|synchronous external abort' "$D/dmesg-before.txt"; then exit 9; fi
capture() {
 dmesg > "$D/dmesg-after.txt"
 cp /proc/interrupts "$D/irq-after.txt"
 cat /sys/kernel/debug/clk/clk_summary > "$D/clocks.txt"
 diff -u "$D/dmesg-before.txt" "$D/dmesg-after.txt" > "$D/dmesg-delta.txt" || true
}
trap capture EXIT
if [ ! -d /sys/module/rk_vcodec ]; then
 printf 'step_wise\n' > /sys/class/thermal/thermal_zone4/policy
 timeout 20 insmod "$P/rk_vcodec-ioctl-error.ko"
fi
[ -L /sys/bus/platform/devices/fdbb0000.iep/driver ]
[ -L /sys/bus/platform/devices/fdbd0000.rkvenc-core/driver ]
[ -L /sys/bus/platform/devices/fdb90000.jpegd/driver ]
cp /proc/interrupts "$D/irq-before.txt"
runuser -u orangepi -- /usr/local/bin/with-mpp timeout 25 /home/orangepi/mpp-7916-iso/bin/iep2_test -w 128 -h 96 -c yuv420sp -C yuv420sp -i "$P/input-three.nv12" -o "$D/hardware.nv12" > "$D/processor.log" 2>&1
capture
trap - EXIT
cat "$D/processor.log"
cat "$D/dmesg-delta.txt"
if grep -Eiq 'Oops:|\bBUG:|WARNING:|page fault|IOMMU fault|timeout|reset failed|new jobs blocked|submissions blocked|synchronous external abort' "$D/dmesg-delta.txt"; then exit 10; fi
python3 - "$D" "$P/reference.nv12" <<'PY'
import pathlib,json,sys,hashlib
d=pathlib.Path(sys.argv[1]);ref=pathlib.Path(sys.argv[2]).read_bytes();out=(d/'hardware.nv12').read_bytes()
assert len(ref)==18432 and len(out)==36864,(len(ref),len(out))
assert out==ref*2,'Two hardware output frames must exactly preserve stationary fields'
def irq(file):
 return sum(sum(map(int,l.split()[1:9])) for l in (d/file).read_text().splitlines() if 'fdbb0000.iep' in l)
delta=irq('irq-after.txt')-irq('irq-before.txt');assert delta>=1,delta
clock=None
for line in (d/'clocks.txt').read_text().splitlines():
 a=line.split()
 if a and a[0]=='clk_iep2p0_core':clock=int(a[4])
assert clock and clock<=200000000,clock
r={'result':'PASS','hardware':'IEP2 fdbb0000','mode':'I5O2, three input frames / five fields -> two progressive outputs','fixture':'stationary fields, nonconstant Y/Cb/Cr columns, identical rows and time; deinterlacing must preserve them exactly','width':128,'height':96,'format':'NV12','input_frames':3,'output_frames':2,'output_bytes':len(out),'comparison':'both frames byte-exact CPU reference; outputs initialized with distinct0xa5/0x5a patterns before submission','output_sha256':hashlib.sha256(out).hexdigest(),'iep_irq_delta':delta,'actual_core_clock_hz':clock,'normal_user':True,'kernel':(d/'uname.txt').read_text().strip(),'boot_id':(d/'boot-id.txt').read_text().strip(),'new_kernel_faults':False,'scope':'basic stationary-field processing only; moving/comb quality, field detection and other modes unqualified; I1O1T explicitly unsupported'}
(d/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r))
PY
echo IEP2_I5O2_STATIONARY_FIELDS_BYTE_EXACT_PASS
