#!/bin/bash
set -euo pipefail
P=/home/orangepi/hw-verify-20261027/mpp-encoder0
CORE=${MPP_ENCODER_CORE:-0}
case "$CORE" in 0) ADDR=fdbd0000;; 1) ADDR=fdbe0000;; *) exit 2;; esac
D=$P/thermal-functional-core$CORE
Z=/sys/class/thermal/thermal_zone4
F=/sys/class/devfreq/$ADDR.rkvenc-core
C=/sys/class/thermal/cooling_device4
mkdir -p "$D"
[ "$(cat "$Z/type")" = center-thermal ]
[ "$(cat "$C/type")" = devfreq-$ADDR.rkvenc-core ]
[ "$(cat "$Z/trip_point_0_temp")" = 115000 ]
[ "$(cat "$Z/trip_point_1_type")" = passive ]
[ "$(cat "$Z/trip_point_1_temp")" = 75000 ]
restore() {
    printf '75000\n' > "$Z/trip_point_1_temp"
    for i in {1..30}; do
        [ "$(cat "$C/cur_state")" = 0 ] && break
        sleep 0.25
    done
}
trap restore EXIT
# This cooling device has real OPP state control but no measured energy model.
# step_wise supports it; power_allocator requires the additional power actor API.
printf 'step_wise\n' > "$Z/policy"
cat "$Z/temp" > "$D/temperature-before.txt"
printf '30000\n' > "$Z/trip_point_1_temp"
for i in {1..30}; do
    [ "$(cat "$C/cur_state")" = 1 ] && break
    sleep 0.25
done
[ "$(cat "$C/cur_state")" = 1 ]
[ "$(cat "$F/cur_freq")" = 100000000 ]
cat "$Z/policy" "$Z/temp" "$Z/trip_point_1_temp" "$C/cur_state" "$F/cur_freq" > "$D/cooling-active.txt"
cat /sys/kernel/debug/clk/clk_summary > "$D/clocks-active.txt"
MPP_ENCODE_OUTPUT_DIR="$P/encode-h264-thermal-$CORE" bash "$P/encode-test-iso.sh" h264 > "$D/h264.log" 2>&1
MPP_ENCODE_OUTPUT_DIR="$P/encode-hevc-thermal-$CORE" bash "$P/encode-test-iso.sh" hevc > "$D/hevc.log" 2>&1
[ "$(cat "$C/cur_state")" = 1 ]
[ "$(cat "$F/cur_freq")" = 100000000 ]
restore
trap - EXIT
[ "$(cat "$Z/trip_point_1_temp")" = 75000 ]
[ "$(cat "$Z/trip_point_0_temp")" = 115000 ]
[ "$(cat "$C/cur_state")" = 0 ]
# Release of a cap is applied on the next real submission by this governor.
MPP_ENCODE_OUTPUT_DIR="$P/encode-h264-recovered-$CORE" bash "$P/encode-test-iso.sh" h264 > "$D/recovered.log" 2>&1
[ "$(cat "$F/cur_freq")" = 200000000 ]
cat /sys/kernel/debug/clk/clk_summary > "$D/clocks-recovered.txt"
python3 - "$P" "$CORE" <<'PY'
import json,pathlib,sys,re
p=pathlib.Path(sys.argv[1]);core=int(sys.argv[2]);d=p/f'thermal-functional-core{core}'
def clock(f):
    for line in (d/f).read_text().splitlines():
        fields=line.split()
        if fields and fields[0]==f'clk_rkvenc{core}_core':
            return int(fields[4])
    raise AssertionError('missing encoder clock')
active=clock('clocks-active.txt');recovered=clock('clocks-recovered.txt')
assert active==100000000 and recovered==198000000,(active,recovered)
r={'result':'PASS','core':core,'governor':'step_wise','trigger':'temporarily lowered passive trip 75C to30C with actual sensor above30C; no emulation or forced cdev state','critical_trip_preserved_c':115,'passive_trip_restored_c':75,'active_clock_hz':active,'recovered_clock_hz':recovered,'hardware_encoding_under_cooling':{c:json.loads((p/f'encode-{c}-thermal-{core}/result.json').read_text()) for c in ['h264','hevc']},'recovered_h264':json.loads((p/f'encode-h264-recovered-{core}/result.json').read_text()),'limitation':'Functional path test; no sustained heating to75C or thermal power calibration'}
(d/'result.json').write_text(json.dumps(r,indent=2)+'\n')
print(json.dumps(r))
PY
