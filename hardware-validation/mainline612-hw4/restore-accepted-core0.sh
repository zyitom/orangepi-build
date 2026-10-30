#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
sha256sum -c <<'SUMS'
6654e62a623627139092ef9d60c722195aac96b38c13655f256c3eb010f26802  /boot/vmlinuz-6.12.114-hw4-mpp-bridge10
f3b9ccfc14f1e6c6c57450b8fba0c44bf26d06dad47df2e71879258551c1f331  /boot/dtb-6.12.114-hw4-mpp-encoder0-thermal2/rockchip/rk3588s-orangepi-5.dtb
9254a6d4fa45d98b97bb8368461333a756e6461db7445689be4de8764fe013ff  /boot/uInitrd-6.12.114-hw4
bf870724fdc043559a8970d0e4c16d48c17456de4dbf459e9dfffb406d9d4354  /usr/local/lib/rk3588-mpp-hw4/profiles/encoder-only/rk_vcodec.ko
d5ce7067e79da577b35cfb2bb53e1ec12bec81a36d7f9a92f756cf7d476a4d6c  /usr/local/lib/rk3588-mpp-hw4/profiles/encoder-only/load-mpp-hw4.sh
SUMS
install -m644 /usr/local/lib/rk3588-mpp-hw4/profiles/encoder-only/rk_vcodec.ko /usr/local/lib/rk3588-mpp-hw4/rk_vcodec.ko
install -m755 /usr/local/lib/rk3588-mpp-hw4/profiles/encoder-only/load-mpp-hw4.sh /usr/local/lib/rk3588-mpp-hw4/load-mpp-hw4.sh
ln -sfn vmlinuz-6.12.114-hw4-mpp-bridge10 /boot/Image
ln -sfn dtb-6.12.114-hw4-mpp-encoder0-thermal2 /boot/dtb
ln -sfn uInitrd-6.12.114-hw4 /boot/uInitrd
systemctl enable rk3588-mpp-hw4.service
sync
readlink /boot/Image /boot/dtb /boot/uInitrd
# Selected for the next ordinary reboot; this does not unload a running module.
