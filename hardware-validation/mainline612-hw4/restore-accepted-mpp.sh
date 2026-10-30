#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
sha256sum -c <<'SUMS'
6654e62a623627139092ef9d60c722195aac96b38c13655f256c3eb010f26802  /boot/vmlinuz-6.12.114-hw4-mpp-bridge10
9d8abef3e526d09c421b2d58d973e82734bd42ddf1f84cf7ced54bb4f2470f3b  /boot/dtb-6.12.114-hw4-mpp-encoder0-jpegdec/rockchip/rk3588s-orangepi-5.dtb
9254a6d4fa45d98b97bb8368461333a756e6461db7445689be4de8764fe013ff  /boot/uInitrd-6.12.114-hw4
ed0eea1a4d4b17c97907d95ee5e148b87ec452ad34701302d74b57d03374518e  /usr/local/lib/rk3588-mpp-hw4/profiles/jpeg-combined/rk_vcodec.ko
7b189afb62a99456c01377a853e24b09016c1872e0fb415d06069a3f8423b601  /usr/local/lib/rk3588-mpp-hw4/profiles/jpeg-combined/load-mpp-hw4.sh
SUMS
install -m644 /usr/local/lib/rk3588-mpp-hw4/profiles/jpeg-combined/rk_vcodec.ko /usr/local/lib/rk3588-mpp-hw4/rk_vcodec.ko
install -m755 /usr/local/lib/rk3588-mpp-hw4/profiles/jpeg-combined/load-mpp-hw4.sh /usr/local/lib/rk3588-mpp-hw4/load-mpp-hw4.sh
ln -sfn vmlinuz-6.12.114-hw4-mpp-bridge10 /boot/Image
ln -sfn dtb-6.12.114-hw4-mpp-encoder0-jpegdec /boot/dtb
ln -sfn uInitrd-6.12.114-hw4 /boot/uInitrd
systemctl enable rk3588-mpp-hw4.service
sync
readlink /boot/Image /boot/dtb /boot/uInitrd
# Selected for the next ordinary reboot; this does not unload a running module.
