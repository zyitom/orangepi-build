#!/bin/bash
# Durable one-shot reproduction of ar0234-camera_0.3.0_arm64.deb (R24).
# Rebuilds the three camera binaries from the frozen reviewed source, stages the
# corrected 0.3.0 metadata, assembles and verifies the deb — fully isolated in
# $OUT (default: ./recipe-test-<ts>). Does NOT touch the final artifact in this
# directory, the accepted R13 bundle, or any tracked repo file.
#
# Usage: bash rebuild-companion-deb.sh [OUT_DIR]
# Requires: aarch64-linux-gnu-g++-13, make, dpkg-deb, sha256sum.
set -euo pipefail

SRC=$(cd "$(dirname "$0")/.." && pwd)                                # frozen source @ 64a5db3
VEND=${VEND:-/home/zyi/Desktop/orangepi-build/external/cache/sources/sun60iw2_packages}
OUT=${1:-recipe-test-$(date +%Y%m%d-%H%M%S)}
case $OUT in /*) ;; *) OUT=$PWD/$OUT;; esac
JOBS=4

# --- authoritative inputs (fail closed on any mismatch) ----------------------
ISP_DEB=$VEND/bullseye/libAWIspApi/libAWIspApi_602_1.0.0_arm64.deb
CED_DEB=$VEND/bullseye/libcedarc/libcedarc-dev_2.0.0_arm64.deb
NBG=$VEND/npu/usr/lib/libNBGlinker.so
VIP=$VEND/npu/usr/lib/libVIPhal.so
check(){ local got; got=$(sha256sum "$1" | cut -d' ' -f1); [[ $got == "$2" ]] || { echo "HASH-MISMATCH $1: $got"; exit 1; }; }
check "$ISP_DEB" 51e72d2d37d9baad27b0700b12ee7c117660159a7af11d4b34b2609618b6ee31
check "$CED_DEB" c1918fd093fa36258222ee3ff59f449626cf0fed9a00d4f0aafe7edb88b7328d
check "$NBG"     de93bb4a7d86af67bc4ca597d12228b9b21b062601b18f33ca30393a2af4a842
check "$VIP"     648444a26a1aeaec0182c0ba348b7a453134b8ccdf8282a211ce4c0f5e5e51a0
command -v aarch64-linux-gnu-g++-13 >/dev/null || { echo "missing aarch64-linux-gnu-g++-13"; exit 1; }
echo "== inputs verified =="

# --- isolated tree (tracked files untouched) ---------------------------------
rm -rf "$OUT"; mkdir -p "$OUT/tree/hwapi" "$OUT/sysroot" "$OUT/stage"
cp -r "$SRC/userspace" "$OUT/tree/userspace"
cp -r "$SRC/hwapi/board-include" "$OUT/tree/hwapi/board-include"

# R18 adjustment (isolated copy only): libNBGlinker.so has undefined viphal_*
# refs, so npu-zerocopy must also link libVIPhal.
MK=$OUT/tree/userspace/Makefile
grep -q -- '-lNBGlinker -lpthread' "$MK" || { echo "npu link line not found in Makefile"; exit 1; }
sed -i 's/-lNBGlinker -lpthread/-lNBGlinker -lVIPhal -lpthread/' "$MK"
grep -q -- '-lNBGlinker -lVIPhal -lpthread' "$MK"

# --- sysroot from vendor materials -------------------------------------------
dpkg-deb -x "$ISP_DEB" "$OUT/sysroot/isp"
dpkg-deb -x "$CED_DEB" "$OUT/sysroot/cedarc"
mkdir -p "$OUT/sysroot/npu"
cp -r "$VEND/npu/usr/include" "$OUT/sysroot/npu/include"
cp "$NBG" "$VIP" "$OUT/sysroot/npu/"

# --- cross-build the three real targets --------------------------------------
# CXXFLAGS as ENV (not make cmdline): command-line assignment would drop the
# Makefile's `+=` additions (-Iinclude/-Ivendor-include/board headers).
cd "$OUT/tree/userspace"
make -j"$JOBS" clean >/dev/null 2>&1 || true
CXX=aarch64-linux-gnu-g++-13 \
CXXFLAGS="-O2 -g -I$OUT/sysroot/isp/usr/include -I$OUT/sysroot/cedarc/usr/include -I$OUT/sysroot/npu/include -L$OUT/sysroot/isp/usr/lib/aarch64-linux-gnu -L$OUT/sysroot/cedarc/usr/lib/aarch64-linux-gnu -L$OUT/sysroot/npu" \
make -j"$JOBS" build/ar0234-3ad build/ar0234-rec build/ar0234-npu-zerocopy
for b in ar0234-3ad ar0234-rec ar0234-npu-zerocopy; do
	file "build/$b" | grep -q 'ARM aarch64' || { echo "$b not aarch64 ELF"; exit 1; }
done
cd - >/dev/null

# --- stage per packaging/build-deb.sh layout + corrected 0.3.0 metadata ------
S=$OUT/stage
install -D -m 755 "$OUT/tree/userspace/build/ar0234-3ad"          "$S/usr/local/bin/ar0234-3ad"
install -D -m 755 "$OUT/tree/userspace/build/ar0234-rec"          "$S/usr/local/bin/ar0234-rec"
install -D -m 755 "$OUT/tree/userspace/build/ar0234-npu-zerocopy" "$S/usr/local/bin/ar0234-npu-zerocopy"
install -D -m 644 "$SRC/userspace/systemd/ar0234-3ad.service" "$S/etc/systemd/system/ar0234-3ad.service"
install -D -m 644 "$SRC/board/99-ar0234-camera.rules" "$S/etc/udev/rules.d/99-ar0234-camera.rules"
install -D -m 644 "$SRC/board/ar0234.conf" "$S/etc/ar0234.conf"
install -d "$S/etc/modules-load.d" "$S/mnt/extsd/ar0234" "$S/DEBIAN"
printf '/etc/ar0234.conf\n' > "$S/DEBIAN/conffiles"
printf '# AR0234 camera on MIPI-A\nvin_v4l2\n' > "$S/etc/modules-load.d/ar0234.conf"
install -D -m 644 "$SRC/board/g2d.conf" "$S/etc/modules-load.d/g2d.conf"
install -m 644 "$SRC/isp/isp_param_3dnr.bin" "$SRC/isp/isp_param_no3dnr.bin" "$S/mnt/extsd/ar0234/"
# 0.3.0 metadata comes from the versioned packaging files (guarded postrm,
# device-tree-compiler Depends) — see packaging commit noted in the README.
install -m 644 "$SRC/packaging/control" "$S/DEBIAN/control"
install -m 755 "$SRC/packaging/postinst" "$S/DEBIAN/postinst"
install -m 755 "$SRC/packaging/prerm"    "$S/DEBIAN/prerm"
install -m 755 "$SRC/packaging/postrm"   "$S/DEBIAN/postrm"

dpkg-deb --build --root-owner-group -Zxz "$S" "$OUT/ar0234-camera_0.3.0_arm64.deb" >/dev/null
echo "== recipe-test deb: $OUT/ar0234-camera_0.3.0_arm64.deb =="
sha256sum "$OUT/ar0234-camera_0.3.0_arm64.deb"; stat -c%s "$OUT/ar0234-camera_0.3.0_arm64.deb"

# --- verify the deb embeds THIS run's binaries + corrected metadata ----------
rm -rf "$OUT/verify-extract"; dpkg-deb -x "$OUT/ar0234-camera_0.3.0_arm64.deb" "$OUT/verify-extract"
for b in ar0234-3ad ar0234-rec ar0234-npu-zerocopy; do
	cmp "$OUT/tree/userspace/build/$b" "$OUT/verify-extract/usr/local/bin/$b" \
		&& echo "EMBED-MATCH $b $(sha256sum "$OUT/verify-extract/usr/local/bin/$b" | cut -d' ' -f1)" \
		|| { echo "EMBED-MISMATCH $b"; exit 1; }
done
dpkg-deb -f "$OUT/ar0234-camera_0.3.0_arm64.deb" Version Depends | sed 's/^/META /'
dpkg-deb -e "$OUT/ar0234-camera_0.3.0_arm64.deb" "$OUT/verify-extract/DEBIAN"
grep -q '^case "$1" in' "$OUT/verify-extract/DEBIAN/postrm" && grep -q 'upgrade|failed-upgrade|disappear' "$OUT/verify-extract/DEBIAN/postrm" \
	&& echo "META postrm guarded" || { echo "META postrm guard missing"; exit 1; }
echo "== NOTE: recipe-test output differs from the final artifact by embedded"
echo "   debug_info paths (different OUT dir) and tar mtimes — that is expected;"
echo "   the delivered artifact stays ar0234-camera_0.3.0_arm64.deb in this dir."
echo "RECIPE-TEST-OK"
