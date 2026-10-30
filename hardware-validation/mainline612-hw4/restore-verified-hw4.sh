#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
sha256sum -c <<'SUMS'
52bcd077e195b5a5e180c67b126ba28e2a755ac08bae7b4ffc8270617c7cb326  /boot/vmlinuz-6.12.114-hw4-fmtfix2
848936557cc592d0e56c869a54b94f7c66c2636384d5970dbd34cdb26512b5b8  /boot/dtb-6.12.114-hw4-vdpu381-trial/rockchip/rk3588s-orangepi-5.dtb
9254a6d4fa45d98b97bb8368461333a756e6461db7445689be4de8764fe013ff  /boot/uInitrd-6.12.114-hw4
SUMS
ln -sfn vmlinuz-6.12.114-hw4-fmtfix2 /boot/Image
ln -sfn dtb-6.12.114-hw4-vdpu381-trial /boot/dtb
ln -sfn uInitrd-6.12.114-hw4 /boot/uInitrd
sync
readlink /boot/Image /boot/dtb /boot/uInitrd
