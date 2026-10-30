#!/bin/bash
set -euo pipefail
[ "$(uname -r)" = 6.12.114-hw4 ]
[ "$(uname -v)" = '#12 SMP PREEMPT_RT Wed Oct 28 23:13:03 CST 2026' ]
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
[ "$(readlink /boot/Image)" = vmlinuz-6.12.114-hw4-panthor12 ]
sha256sum --status -c <<'BINDING'
19b0c598a4ffea6efd1af5db5a105c6f0ce6b9b1f85f23575f8ca5426667af84  /boot/Image
b60389dcc54c9abe9695064123534b819a788a473ae48e03c6f264ee7f9a5373  /boot/dtb/rockchip/rk3588s-orangepi-5.dtb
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
