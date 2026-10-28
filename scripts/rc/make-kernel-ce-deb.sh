#!/bin/bash
# make-kernel-ce-deb.sh — isolate-and-repack a linux-image deb with a repaired
# kernel (tracked; used for the CE-chain RC kernels 1.0.2+ce3 / 1.0.1+ce3).
# Payload-preserving: everything except /boot/{vmlinux,System.map,config}-$KVER
# (modules, DEBIAN maintainer scripts) is reused byte-identical from the OLD
# deb; only control Version/Installed-Size and md5sums are regenerated.
# usage: make-kernel-ce-deb.sh <old.deb> <new-version> <newImage> <newSystem.map> <.config> <outdir>
set -euo pipefail
OLDDEB="$1"; NEWVER="$2"; IMG="$3"; SMAP="$4"; CFG="$5"; OUT="$6"
KVER=6.6.98-rt58-sun60iw2
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
dpkg-deb -R "$OLDDEB" "$WORK/ext"
B="$WORK/ext/boot"
cp "$IMG"  "$B/vmlinux-$KVER"      # BSP convention: /boot/vmlinux-<kver> IS the raw arm64 Image
cp "$SMAP" "$B/System.map-$KVER"
cp "$CFG"  "$B/config-$KVER"
sed -i "s/^Version: .*/Version: $NEWVER/" "$WORK/ext/DEBIAN/control"
SZ=$(du -sk "$WORK/ext" | awk '{print $1}')
sed -i "s/^Installed-Size: .*/Installed-Size: $SZ/" "$WORK/ext/DEBIAN/control"
( cd "$WORK/ext" && find . -type f -not -path "./DEBIAN/*" -print0 | xargs -0 md5sum > DEBIAN/md5sums )
NAME=$(dpkg-deb -f "$OLDDEB" Package)
mkdir -p "$OUT"
# NOTE: build from the ACTUAL $WORK/ext path (never cwd-relative)
dpkg-deb -b --root-owner-group "$WORK/ext" "$OUT/${NAME}_${NEWVER}_arm64.deb"
sha256sum "$OUT/${NAME}_${NEWVER}_arm64.deb"
