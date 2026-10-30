#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
sha256sum -c <<'SUMS'
578a1ac2cc85b9dacde6b2f96e89aa78c922dce71de81d644431cfd7676aaa28  /usr/local/lib/rk3588-rga3-hw4/rga3.ko
bc6ce4086bf9d4792efbb1c60e7712d3de644af9850c4fd81daa155730b417f2  /boot/dtb-6.12.114-hw4-rga3-core0-only/rockchip/rk3588s-orangepi-5.dtb
6654e62a623627139092ef9d60c722195aac96b38c13655f256c3eb010f26802  /boot/vmlinuz-6.12.114-hw4-mpp-bridge10
SUMS
bash /home/orangepi/hw-verify-20261027/mpp-jpegdec/select-jpeg-combined.sh
ln -sfn dtb-6.12.114-hw4-rga3-core0-only /boot/dtb
systemctl enable rk3588-rga3-hw4.service
sync
readlink /boot/Image /boot/dtb /boot/uInitrd
# Selects the next boot; no live module unload or forced reboot.
