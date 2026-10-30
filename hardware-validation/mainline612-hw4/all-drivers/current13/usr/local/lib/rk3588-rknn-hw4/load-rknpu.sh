#!/bin/bash
set -euo pipefail
/usr/local/lib/rk3588-rknn-hw4/matches-rknn-profile.sh
[ ! -d /sys/module/rocket ]
[ ! -e /dev/accel/accel0 ]
sha256sum --status -c <<'MODULE'
9acb351333a9447f21b8ebaade97de5a7c15990cb240ae8d80039086df7690b8  /usr/local/lib/rk3588-rknn-hw4/rknpu.ko
MODULE
for name in rockchip_iommu_is_enabled rockchip_iommu_disable rockchip_iommu_enable;do grep -qw "$name" /proc/kallsyms;done
if [ ! -d /sys/module/rknpu ];then insmod /usr/local/lib/rk3588-rknn-hw4/rknpu.ko;fi
[ -L /sys/bus/platform/devices/fdab0000.npu/driver ]
[ "$(cat /sys/class/devfreq/fdab0000.npu/available_frequencies | xargs)" = '100000000 200000000' ]
Z=/sys/class/thermal/thermal_zone6
[ "$(cat "$Z/type")" = npu-thermal ]
python3 - "$Z" <<'CHECK'
from pathlib import Path
import sys
p=Path(sys.argv[1]);trips={(f.read_text().strip(),int(f.with_name(f.name.replace('_type','_temp')).read_text())) for f in p.glob('trip_point_*_type')}
assert ('passive',75000) in trips and ('critical',115000) in trips
assert list(p.glob('cdev[0-9]*'))
CHECK
printf 'step_wise\n' > "$Z/policy"
found=0
for node in /sys/class/drm/renderD*;do
 [ "$(basename "$(readlink -f "$node/device/driver")")" = RKNPU ] || continue
 chgrp video /dev/dri/"$(basename "$node")"
 chmod 0660 /dev/dri/"$(basename "$node")"
 found=$((found+1))
done
[ "$found" = 1 ]
