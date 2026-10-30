#!/bin/bash
# Restore original 6.12.114 boot selection. Does not reboot or edit original files.
set -euo pipefail
[ "$(id -u)" = 0 ]
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
sha256sum -c <<'SUMS'
2818f6cc1a72cc9a9258073a05db1752a4b44a40c10ea870c4a693b668ee724e  /boot/vmlinuz-6.12.114
86b40bd7307214125024077093c6a47378cc35f05fdfaa169b1bb34af27ada40  /boot/uInitrd-6.12.114
4e3fbeeaee3e0c2e27a45c930332afe55446623376e74dcf20df507431b1491e  /boot/dtb-6.12.114/rockchip/rk3588s-orangepi-5.dtb
5bdb24a502a1cafefbb0dd1e29a84f47f0a28f55680cb7c1a558bebed0560fe8  /boot/orangepiEnv.txt
SUMS
ln -sfn vmlinuz-6.12.114 /boot/Image
ln -sfn dtb-6.12.114 /boot/dtb
ln -sfn uInitrd-6.12.114 /boot/uInitrd
sync
readlink /boot/Image; readlink /boot/dtb; readlink /boot/uInitrd
echo 'Original baseline selected for the next normal reboot.'
