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
count=0
for pair in 0:fdb60000 1:fdb70000;do
 core=${pair%%:*};addr=${pair##*:}
 if [ -d /sys/bus/platform/devices/$addr.rga ];then
  [ "$(tr -d '\000' </sys/firmware/devicetree/base/rga@$addr/compatible)" = rockchip,rga3_core$core ]
  count=$((count+1))
 fi
done
[ "$count" = 1 ]
