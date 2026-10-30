#!/bin/bash
set -euo pipefail
/usr/local/lib/rk3588-rga3-hw4/matches-rga3-hw4.sh
echo 'db930be1ebc48283df538573dd28b24cfaef041a87f30a1550cff7e8182b85b3  /usr/local/lib/rk3588-rga3-hw4/rga3.ko' | sha256sum -c
if [ -d /sys/bus/platform/devices/fdb60000.rga ];then ADDR=fdb60000;MMU=fdb60f00;else ADDR=fdb70000;MMU=fdb70f00;fi
[ -L /sys/bus/platform/devices/$MMU.iommu/driver ]
if [ ! -d /sys/module/rga3 ];then /sbin/insmod /usr/local/lib/rk3588-rga3-hw4/rga3.ko;fi
[ -L /sys/bus/platform/devices/$ADDR.rga/driver ]
[ -L /sys/bus/platform/devices/$ADDR.rga/iommu_group ]
[ -c /dev/rga ];chgrp video /dev/rga;chmod 0660 /dev/rga
