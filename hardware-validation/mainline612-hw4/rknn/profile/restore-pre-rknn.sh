#!/bin/bash
# Restore the exact accepted Panthor #12 / Rocket boot and service combination.
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
B=/usr/local/lib/rk3588-rknn-hw4/pre-rknn/board-before.tgz
sha256sum --status -c <<'SUMS'
bd9830b4b6e0d185170b0f8c32f2789c58b011755e6b99743efeb3869889f25d  /usr/local/lib/rk3588-rknn-hw4/pre-rknn/board-before.tgz
SUMS
/usr/local/lib/rk3588-hw4/restore-accepted-extended.sh --check-only
if [ "${1:-}" = --check-only ];then exit 0;fi
/usr/local/lib/rk3588-hw4/restore-accepted-extended.sh
tar -C / -xzf "$B"
systemctl disable rk3588-rknn-hw4.service || true
systemctl daemon-reload
systemctl enable rk3588-extra-hw4.service rk3588-rga3-hw4.service rk3588-mpp-hw4.service rk3588-tested-cpu-hw4.service
sync
# Only selects next ordinary boot; does not unload or reset live devices.
