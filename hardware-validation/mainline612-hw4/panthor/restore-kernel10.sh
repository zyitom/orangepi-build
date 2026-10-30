#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
sha256sum -c <<'SUMS'
6654e62a623627139092ef9d60c722195aac96b38c13655f256c3eb010f26802  /boot/vmlinuz-6.12.114-hw4-mpp-bridge10
b60389dcc54c9abe9695064123534b819a788a473ae48e03c6f264ee7f9a5373  /boot/dtb-6.12.114-hw4-iep2-rga3-mpp/rockchip/rk3588s-orangepi-5.dtb
9254a6d4fa45d98b97bb8368461333a756e6461db7445689be4de8764fe013ff  /boot/uInitrd-6.12.114-hw4
e5b21cde0773feed90c01e9a791636906353f3bbd6cc3d97a41acfc5ab222ab3  /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-rga3-hw4/matches-rga3-hw4.sh
f8887de8412a324d3b2af2bb95c8d9eafdd56ce61c5592912e19e26b6a2ac2e7  /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-rga3-hw4/load-rga3-hw4.sh
efbed6b284c0376e7931d81a0438a42d2ff58b831d2e83d9c3d372a28a310dcd  /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-mpp-hw4/load-mpp-hw4.sh
5d89a8eb8f92964d6993b9695a9dc3caf444de93e2a5fd83c1243f92eaf12639  /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh
882eaceebe94bad4c091b06a2ce623c77f272736d752aed65c92ebaf73545e41  /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-hw4/apply-tested-cpu-profile.sh
3fac1b6c9d16926b6f1901aa05944a3facad2e895575cfd647e7d7e97dbf0d8a  /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/etc/systemd/system/rk3588-mpp-hw4.service
000796a4cd51ce37b39faa0fbc1405b7f68d29bd32aa4960ab4af65364e95c92  /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/etc/systemd/system/rk3588-tested-cpu-hw4.service
SUMS
if [ "${1:-}" = --check-only ]; then exit 0; fi
install -m755 /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-rga3-hw4/matches-rga3-hw4.sh /usr/local/lib/rk3588-rga3-hw4/matches-rga3-hw4.sh
install -m755 /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-rga3-hw4/load-rga3-hw4.sh /usr/local/lib/rk3588-rga3-hw4/load-rga3-hw4.sh
install -m755 /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-mpp-hw4/load-mpp-hw4.sh /usr/local/lib/rk3588-mpp-hw4/load-mpp-hw4.sh
install -m755 /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh /usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh
install -m755 /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/usr/local/lib/rk3588-hw4/apply-tested-cpu-profile.sh /usr/local/lib/rk3588-hw4/apply-tested-cpu-profile.sh
install -m644 /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/etc/systemd/system/rk3588-mpp-hw4.service /etc/systemd/system/rk3588-mpp-hw4.service
install -m644 /home/orangepi/hw-verify-20261027/rga-gpu-repair/kernel12/before/etc/systemd/system/rk3588-tested-cpu-hw4.service /etc/systemd/system/rk3588-tested-cpu-hw4.service
ln -sfn vmlinuz-6.12.114-hw4-mpp-bridge10 /boot/Image
systemctl daemon-reload
sync
# Select next ordinary boot; no live driver unload or automatic reboot.
