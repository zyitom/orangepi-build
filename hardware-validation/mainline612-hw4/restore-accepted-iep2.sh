#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
sha256sum -c <<'SUMS'
6654e62a623627139092ef9d60c722195aac96b38c13655f256c3eb010f26802  /boot/vmlinuz-6.12.114-hw4-mpp-bridge10
b60389dcc54c9abe9695064123534b819a788a473ae48e03c6f264ee7f9a5373  /boot/dtb-6.12.114-hw4-iep2-rga3-mpp/rockchip/rk3588s-orangepi-5.dtb
9254a6d4fa45d98b97bb8368461333a756e6461db7445689be4de8764fe013ff  /boot/uInitrd-6.12.114-hw4
578a1ac2cc85b9dacde6b2f96e89aa78c922dce71de81d644431cfd7676aaa28  /usr/local/lib/rk3588-rga3-hw4/rga3.ko
940b5a51b5944a1c0815b26928ce688a352d4c33bcecd176c404bb64e31ba5de  /usr/local/lib/rk3588-mpp-hw4/profiles/iep-combined/rk_vcodec.ko
efbed6b284c0376e7931d81a0438a42d2ff58b831d2e83d9c3d372a28a310dcd  /usr/local/lib/rk3588-mpp-hw4/profiles/iep-combined/load-mpp-hw4.sh
SUMS
install -m644 /usr/local/lib/rk3588-mpp-hw4/profiles/iep-combined/rk_vcodec.ko /usr/local/lib/rk3588-mpp-hw4/rk_vcodec.ko
install -m755 /usr/local/lib/rk3588-mpp-hw4/profiles/iep-combined/load-mpp-hw4.sh /usr/local/lib/rk3588-mpp-hw4/load-mpp-hw4.sh
ln -sfn vmlinuz-6.12.114-hw4-mpp-bridge10 /boot/Image
ln -sfn dtb-6.12.114-hw4-iep2-rga3-mpp /boot/dtb
ln -sfn uInitrd-6.12.114-hw4 /boot/uInitrd
systemctl enable rk3588-mpp-hw4.service rk3588-rga3-hw4.service
sync
readlink /boot/Image /boot/dtb /boot/uInitrd
# Selects next ordinary boot; does not unload a running module or reboot.
