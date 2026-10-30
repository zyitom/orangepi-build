#!/bin/bash
set -euo pipefail
[ "$(uname -r)" = 6.12.114-hw4 ]
[ "$(uname -v)" = '#13 SMP PREEMPT_RT Thu Oct 29 00:17:29 CST 2026' ]
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
[ "$(readlink /boot/Image)" = vmlinuz-6.12.114-hw4-rknn13 ]
sha256sum --status -c <<'BINDING'
2577c0f6c4ef7aab0328cf571e69f4854abf7265dcfd5084e8e3a0f5e2b01b98  /boot/Image
18c2805fec1fd3d73f2a057ac87b1e5d09227d516ea603015bfb1d6072d76d5d  /boot/dtb/rockchip/rk3588s-orangepi-5.dtb
BINDING
for symbol in rockchip_pmu_idle_request rockchip_iommu_disable rockchip_iommu_enable rockchip_iommu_mask_irq; do
    # CONFIG_KALLSYMS_ALL is off; kallsyms exposes text functions, not ksymtab.
    grep -qw "$symbol" /proc/kallsyms
done
sha256sum -c <<'SUMS'
940b5a51b5944a1c0815b26928ce688a352d4c33bcecd176c404bb64e31ba5de  /usr/local/lib/rk3588-mpp-hw4/rk_vcodec.ko
SUMS
Z=/sys/class/thermal/thermal_zone4
[ "$(cat "$Z/type")" = center-thermal ]
[ "$(cat "$Z/trip_point_0_temp")" = 115000 ]
[ "$(cat "$Z/trip_point_1_type")" = passive ]
[ "$(cat "$Z/trip_point_1_temp")" = 75000 ]
# No measured energy model is claimed. Use the state-based automatic governor.
printf 'step_wise\n' > "$Z/policy"
if [ ! -d /sys/module/rk_vcodec ]; then
    /sbin/insmod /usr/local/lib/rk3588-mpp-hw4/rk_vcodec.ko
fi
[ -L /sys/bus/platform/devices/fdbd0000.rkvenc-core/driver ]
[ -c /dev/mpp_service ]
[ -L /sys/bus/platform/devices/fdb90000.jpegd/driver ]
[ -L /sys/bus/platform/devices/fdbb0000.iep/driver ]
