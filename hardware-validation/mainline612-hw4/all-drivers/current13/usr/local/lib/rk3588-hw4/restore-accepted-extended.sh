#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
sha256sum -c <<'SUMS'
19b0c598a4ffea6efd1af5db5a105c6f0ce6b9b1f85f23575f8ca5426667af84  /boot/vmlinuz-6.12.114-hw4-panthor12
b60389dcc54c9abe9695064123534b819a788a473ae48e03c6f264ee7f9a5373  /boot/dtb-6.12.114-hw4-iep2-rga3-mpp/rockchip/rk3588s-orangepi-5.dtb
9254a6d4fa45d98b97bb8368461333a756e6461db7445689be4de8764fe013ff  /boot/uInitrd-6.12.114-hw4
940b5a51b5944a1c0815b26928ce688a352d4c33bcecd176c404bb64e31ba5de  /usr/local/lib/rk3588-mpp-hw4/profiles/iep-combined/rk_vcodec.ko
f1bfdb3a66332ba4045117f9c4c30b48cc147207bd5682e2402f3465e0b1da92  /usr/local/lib/rk3588-vdec7-hw4/profiles/layout-checked/rockchip-vdec7.ko
ca877c61c62db2b5304ed0fc248de3d32dec0bffc9735f57f0e6bd04191d359d  /usr/local/lib/rk3588-rga3-hw4/profiles/clockfix-20261028/rga3.ko
f8887de8412a324d3b2af2bb95c8d9eafdd56ce61c5592912e19e26b6a2ac2e7  /usr/local/lib/rk3588-rga3-hw4/profiles/clockfix-20261028/load-rga3-hw4.sh
e9c32561aee8afaa20bd84711c58edaeb90567217764ba34594533d42e6adb4a  /usr/local/lib/rk3588-hw4/profiles/panthor12/matches-rga3-hw4.sh
c568d90c4b40e04228080492ba5a766bf900f6b7d85641b40a8588839896b858  /usr/local/lib/rk3588-hw4/profiles/extended/with-rusticl
004bdfe906b64e10c64e664dfa566ed2f1032ae01c2eb9979dcd0f0e01714702  /usr/local/lib/rk3588-hw4/profiles/extended/with-v4l2-crop
882eaceebe94bad4c091b06a2ce623c77f272736d752aed65c92ebaf73545e41  /usr/local/lib/rk3588-hw4/profiles/extended/apply-tested-cpu-profile.sh
cc2a108ae30aef9944762704d272e18323e1653952c7124d4939c2090eb2a6a6  /usr/local/lib/rk3588-hw4/profiles/panthor12/matches-tested-cpu-profile.sh
000796a4cd51ce37b39faa0fbc1405b7f68d29bd32aa4960ab4af65364e95c92  /usr/local/lib/rk3588-hw4/profiles/extended/rk3588-tested-cpu-hw4.service
SUMS
sha256sum -c <<'CURRENT'
e9c32561aee8afaa20bd84711c58edaeb90567217764ba34594533d42e6adb4a  /usr/local/lib/rk3588-hw4/profiles/panthor12/matches-rga3-hw4.sh
77cae6e8a2b99e1b8f408a66f33ab2dfcedaf16954ef5ffe62b41d5a83e07c71  /usr/local/lib/rk3588-hw4/profiles/panthor12/load-mpp-hw4.sh
cc2a108ae30aef9944762704d272e18323e1653952c7124d4939c2090eb2a6a6  /usr/local/lib/rk3588-hw4/profiles/panthor12/matches-tested-cpu-profile.sh
63de29a5c500860a50667c2121fac4d0b762cea60a4e6698f4dac79c511fc08f  /usr/local/lib/rk3588-hw4/profiles/panthor12/rk3588-mpp-hw4.service
CURRENT
if [ "${1:-}" = --check-only ];then exit 0;fi
install -m644 /usr/local/lib/rk3588-mpp-hw4/profiles/iep-combined/rk_vcodec.ko /usr/local/lib/rk3588-mpp-hw4/rk_vcodec.ko
install -m755 /usr/local/lib/rk3588-hw4/profiles/panthor12/load-mpp-hw4.sh /usr/local/lib/rk3588-mpp-hw4/load-mpp-hw4.sh
install -m644 /usr/local/lib/rk3588-vdec7-hw4/profiles/layout-checked/rockchip-vdec7.ko /usr/lib/modules/6.12.114-hw4/extra/rockchip-vdec7.ko
install -m644 /usr/local/lib/rk3588-rga3-hw4/profiles/clockfix-20261028/rga3.ko /usr/local/lib/rk3588-rga3-hw4/rga3.ko
install -m755 /usr/local/lib/rk3588-rga3-hw4/profiles/clockfix-20261028/load-rga3-hw4.sh /usr/local/lib/rk3588-rga3-hw4/load-rga3-hw4.sh
install -m755 /usr/local/lib/rk3588-hw4/profiles/panthor12/matches-rga3-hw4.sh /usr/local/lib/rk3588-rga3-hw4/matches-rga3-hw4.sh
install -m755 /usr/local/lib/rk3588-hw4/profiles/extended/with-rusticl /usr/local/bin/with-rusticl
install -m755 /usr/local/lib/rk3588-hw4/profiles/extended/with-v4l2-crop /usr/local/bin/with-v4l2-crop
ln -sfn vmlinuz-6.12.114-hw4-panthor12 /boot/Image
ln -sfn dtb-6.12.114-hw4-iep2-rga3-mpp /boot/dtb
ln -sfn uInitrd-6.12.114-hw4 /boot/uInitrd
install -m755 /usr/local/lib/rk3588-hw4/profiles/extended/apply-tested-cpu-profile.sh /usr/local/lib/rk3588-hw4/apply-tested-cpu-profile.sh
install -m755 /usr/local/lib/rk3588-hw4/profiles/panthor12/matches-tested-cpu-profile.sh /usr/local/lib/rk3588-hw4/matches-tested-cpu-profile.sh
install -m644 /usr/local/lib/rk3588-hw4/profiles/extended/rk3588-tested-cpu-hw4.service /etc/systemd/system/rk3588-tested-cpu-hw4.service
install -m644 /usr/local/lib/rk3588-hw4/profiles/panthor12/rk3588-mpp-hw4.service /etc/systemd/system/rk3588-mpp-hw4.service
systemctl daemon-reload
systemctl enable rk3588-tested-cpu-hw4.service
/sbin/depmod 6.12.114-hw4
sync
# Select next ordinary boot; no live unload, reboot or system-library overwrite.
