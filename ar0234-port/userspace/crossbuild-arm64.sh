#!/bin/sh
# Companion arm64 build for the camera userspace (review C6 evidence).
#
# The board build is native (make && sudo make install on the Zero3W); this
# script produces the same binaries on a build host, linking the REAL vendor
# ISP libraries from the sun60iw2 rootfs material. It is evidence, not
# packaging: the shipped artifact remains the on-board deb.
#
# Needs: g++-aarch64-linux-gnu, and the vendor deb
#   external/cache/sources/sun60iw2_packages/bullseye/libAWIspApi/
#     libAWIspApi_602_1.0.0_arm64.deb   (libAWIspApi/libisp/libisp_ini + headers)
#
# Usage: sh ar0234-port/userspace/crossbuild-arm64.sh [output-dir]
set -e
PORT=$(cd "$(dirname "$0")/.." && pwd)
REPO=$(cd "$PORT/.." && pwd)
OUT=${1:-/tmp/ar0234-cross}
DEB="$REPO/external/cache/sources/sun60iw2_packages/bullseye/libAWIspApi/libAWIspApi_602_1.0.0_arm64.deb"

CXX=${CXX:-aarch64-linux-gnu-g++-13}
command -v "$CXX" >/dev/null || CXX=aarch64-linux-gnu-g++
command -v "$CXX" >/dev/null || { echo "no aarch64-linux-gnu-g++ (apt install g++-aarch64-linux-gnu)"; exit 1; }
[ -f "$DEB" ] || { echo "vendor deb missing: $DEB"; exit 1; }

mkdir -p "$OUT/obj" "$OUT/isp-libs"
dpkg-deb -x "$DEB" "$OUT/isp-libs/"
LIBDIR=$OUT/isp-libs/usr/lib/aarch64-linux-gnu

FLAGS="-std=c++20 -O2 -g -Wall -Wextra -Wno-missing-field-initializers \
       -I$PORT/userspace/include -I$PORT/userspace/vendor-include \
       -I$OUT/isp-libs/usr/include"

# the binaries that changed in the 2026-10-25 review round (C4/C5) plus
# everything ar0234-3ad links
for f in src/v4l2.cpp src/isp3a.cpp src/ar0234conf.cpp src/pinned_param_guard.cpp \
         apps/ar0234-3ad.cpp; do
	"$CXX" $FLAGS -c "$PORT/userspace/$f" -o "$OUT/obj/$(basename "$f" .cpp).o"
done
"$CXX" $FLAGS -o "$OUT/ar0234-3ad" "$OUT"/obj/*.o \
	-L"$LIBDIR" -lAWIspApi -lisp -lisp_ini -lpthread
file "$OUT/ar0234-3ad"
sha256sum "$OUT/ar0234-3ad"
