#!/bin/bash
# Match the accepted #10 main boot slot; do not affect other kernels/DTs.
set -euo pipefail
[ "$(uname -r)" = 6.12.114-hw4 ]
[ "$(uname -v)" = '#10 SMP PREEMPT_RT Wed Oct 28 00:33:16 CST 2026' ]
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
[ "$(readlink /boot/Image)" = vmlinuz-6.12.114-hw4-mpp-bridge10 ]
[ "$(readlink /boot/dtb)" = dtb-6.12.114-hw4-iep2-rga3-mpp ]
sha256sum --status -c <<'SUMS'
6654e62a623627139092ef9d60c722195aac96b38c13655f256c3eb010f26802  /boot/Image
b60389dcc54c9abe9695064123534b819a788a473ae48e03c6f264ee7f9a5373  /boot/dtb/rockchip/rk3588s-orangepi-5.dtb
SUMS
