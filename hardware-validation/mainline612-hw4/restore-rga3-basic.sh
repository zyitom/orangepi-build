#!/bin/bash
set -euo pipefail
[ "$(findmnt -no UUID /)" = dfc3fd05-53e0-4724-acd2-4dfebce826f3 ]
echo '578a1ac2cc85b9dacde6b2f96e89aa78c922dce71de81d644431cfd7676aaa28  /usr/local/lib/rk3588-rga3-hw4/profiles/verified-basic/rga3.ko' | sha256sum -c
install -m644 /usr/local/lib/rk3588-rga3-hw4/profiles/verified-basic/rga3.ko /usr/local/lib/rk3588-rga3-hw4/rga3.ko
install -m755 /usr/local/lib/rk3588-rga3-hw4/profiles/verified-basic/load-rga3-hw4.sh /usr/local/lib/rk3588-rga3-hw4/load-rga3-hw4.sh
install -m755 /usr/local/lib/rk3588-rga3-hw4/profiles/verified-basic/matches-rga3-hw4.sh /usr/local/lib/rk3588-rga3-hw4/matches-rga3-hw4.sh
sync
# Next ordinary boot only; does not live-unload or reboot.
