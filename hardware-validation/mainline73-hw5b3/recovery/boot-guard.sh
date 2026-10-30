#!/bin/bash
set -euo pipefail
[ "$(readlink /boot/Image)" = vmlinuz-7.3.0-hw5b ] || exit 0
[ ! -e /run/rk3588-hw5b3-validated ] || exit 0
/usr/local/lib/rk3588-rtc14/restore-current14.py
logger -t rk3588-hw5b3 '7.3 validation missing; selected verified current14 profile for ordinary recovery reboot'
systemctl reboot
