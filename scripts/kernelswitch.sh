#!/bin/sh
# kernelswitch <version>  — flip /boot symlinks to the given kernel and reboot.
# e.g.: kernelswitch 6.12.114 | kernelswitch 6.12.69-vendor | kernelswitch 6.1.99-rt36-rockchip-rk3588
# Requires: /boot/vmlinuz-<v>, /boot/dtb-<v>/ (dir), /boot/uInitrd-<v>, /lib/modules/<v>
set -e
V="$1"
[ -z "$V" ] && { echo "usage: kernelswitch <version>"; ls /boot | grep '^vmlinuz-' | sed 's/vmlinuz-//'; exit 1; }
[ -f "/boot/vmlinuz-$V" ] || { echo "no /boot/vmlinuz-$V"; exit 1; }
[ -d "/boot/dtb-$V" ] || { echo "no /boot/dtb-$V"; exit 1; }
[ -f "/boot/uInitrd-$V" ] || { echo "no /boot/uInitrd-$V (run: sudo update-initramfs -c -k $V)"; exit 1; }
[ -d "/lib/modules/$V" ] || { echo "no /lib/modules/$V"; exit 1; }
ln -sfn "vmlinuz-$V" /boot/Image
ln -sfn "dtb-$V" /boot/dtb
ln -sfn "uInitrd-$V" /boot/uInitrd
echo "switched to $V; current: $(readlink /boot/Image)"
echo "rebooting in 3s..."; sleep 3; reboot
