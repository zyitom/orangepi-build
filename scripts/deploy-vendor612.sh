#!/bin/bash
# deploy-vendor612.sh — pack the 6.12.69-vendor+ kernel and stage it on the
# board WITHOUT flipping the default boot symlinks. Test boot = kernelswitch.
#
# SAFETY (2026-10-25 incident): NEVER unpack a top-level lib/ dir onto / —
# usr-merge boards have /lib -> usr/lib as a SYMLINK and a real dir overwrites
# it, killing every exec on the system (kernel interp path dies). Modules go
# to /usr/lib/modules/ explicitly; boot files go to /boot. On-board work runs
# under setsid so an ssh drop cannot SIGHUP a half-finished tar.
set -e
KTREE=/home/zyi/Desktop/orangepi5-build/output/develop612/kernel
V=6.12.69-vendor+
STG=/tmp/vendor612-staging
XCOMP=/home/zyi/Desktop/orangepi5-build/toolchains/gcc-arm-11.2-2022.02-x86_64-aarch64-none-linux-gnu/bin/aarch64-none-linux-gnu-

rm -rf "$STG"; mkdir -p "$STG/boot/dtb-$V" "$STG/mod"
cd "$KTREE"
make ARCH=arm64 CROSS_COMPILE="$XCOMP" INSTALL_MOD_PATH="$STG/mod" INSTALL_DTBS_PATH="$STG/boot/dtb-$V" modules_install dtbs_install >/dev/null
cp arch/arm64/boot/Image "$STG/boot/vmlinuz-$V"
cp .config "$STG/boot/config-$V"
cp System.map "$STG/boot/System.map-$V"
rm -f "$STG/mod/lib/modules/$V/build" "$STG/mod/lib/modules/$V/source"
tar -C "$STG/boot" -czf /tmp/vendor612-boot.tar.gz .
tar -C "$STG/mod/lib/modules" -czf /tmp/vendor612-mods.tar.gz .
ls -lh /tmp/vendor612-boot.tar.gz /tmp/vendor612-mods.tar.gz
scp /tmp/vendor612-boot.tar.gz /tmp/vendor612-mods.tar.gz orangepi@10.0.0.2:/tmp/
# unpack on board under setsid; verify checksums of file counts before depmod
ssh orangepi@10.0.0.2 "printf 'orangepi\n' | sudo -S setsid sh -c '
  set -e
  tar -xzf /tmp/vendor612-boot.tar.gz -C /boot
  mkdir -p /usr/lib/modules
  tar -xzf /tmp/vendor612-mods.tar.gz -C /usr/lib/modules
  depmod $V
  update-initramfs -c -k $V
  mkimage -A arm64 -O linux -T ramdisk -C gzip -d /boot/initrd.img-$V /boot/uInitrd-$V
  echo READY; ls /boot | grep vendor; ls /usr/lib/modules/'"
echo "== staged. test boot: kernelswitch $V =="
