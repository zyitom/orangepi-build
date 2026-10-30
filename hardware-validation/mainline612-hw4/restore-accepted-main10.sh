#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
echo '4e0cfc59415a4f200379f2b258162f08494c30cdcb3cc2583997c14d0d9fb55f  /usr/local/lib/rk3588-vdec7-hw4/profiles/main10/rockchip-vdec7.ko' | sha256sum -c
bash /home/orangepi/hw-verify-20261027/iep2/restore-accepted-iep2.sh
install -m644 /usr/local/lib/rk3588-vdec7-hw4/profiles/main10/rockchip-vdec7.ko /usr/lib/modules/6.12.114-hw4/extra/rockchip-vdec7.ko
/sbin/depmod 6.12.114-hw4
sync
# Selects current accepted combination for next ordinary boot; no live unload/reboot.
