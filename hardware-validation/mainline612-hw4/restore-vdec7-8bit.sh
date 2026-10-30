#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
echo 'a728b35554fb37dadd4416a95b68866eca8098dd0e27d71a4af9da1b88e398ed  /usr/local/lib/rk3588-vdec7-hw4/profiles/verified8bit/rockchip-vdec7.ko' | sha256sum -c
install -m644 /usr/local/lib/rk3588-vdec7-hw4/profiles/verified8bit/rockchip-vdec7.ko /usr/lib/modules/6.12.114-hw4/extra/rockchip-vdec7.ko
/sbin/depmod 6.12.114-hw4
sync
# Restores module file for next ordinary boot; no live unload or reboot.
