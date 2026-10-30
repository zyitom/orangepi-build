#!/bin/bash
set -euo pipefail
[ "$(uname -r)" = 6.12.114-hw4 ]
[ "$(uname -v)" = '#10 SMP PREEMPT_RT Wed Oct 28 00:33:16 CST 2026' ]
count=0
for pair in 0:fdb60000 1:fdb70000;do
 core=${pair%%:*};addr=${pair##*:}
 if [ -d /sys/bus/platform/devices/$addr.rga ];then
  [ "$(tr -d '\000' </sys/firmware/devicetree/base/rga@$addr/compatible)" = rockchip,rga3_core$core ]
  count=$((count+1))
 fi
done
[ "$count" = 1 ]
