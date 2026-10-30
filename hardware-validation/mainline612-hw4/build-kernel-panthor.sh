#!/bin/bash
# Apply the verified four-fix Panthor backport to the configured #10 hw4 tree.
# Builds only. Installation, helper changes and ordinary reboot are separate.
set -euo pipefail
S=$(cd -- "$(dirname -- "$0")" && pwd)
K=$(realpath -- "${1:?configured Linux 6.12.114-hw4 tree with original hw4 bridge patches required}")
ROOT=$(cd "$S/../.." && pwd)
CROSS=${CROSS_COMPILE:-$ROOT/toolchains/gcc-arm-11.2-2022.02-x86_64-aarch64-none-linux-gnu/bin/aarch64-none-linux-gnu-}
[ "$(make -s -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" kernelrelease)" = 6.12.114-hw4 ]
FILE=drivers/gpu/drm/panthor/panthor_sched.c
HASH=$(sha256sum "$K/$FILE"); HASH=${HASH%% *}
case "$HASH" in
 a09f0080ff877e46ea58758b78f71448d4f40c32037481f21571bd2e92724f80)
  patch -d "$K" -p1 --fuzz=0 < "$S/patches/kernel-panthor-timer-6.12.114.patch"
  ;;
 0ca7e1b1106b53e346576e090d8f3633b3d3e3b500e54b2b08346abeaca72042) ;;
 *) echo 'Panthor source differs from both verified original and patched versions' >&2; exit 1 ;;
esac
cmp "$K/$FILE" "$S/panthor/panthor_sched.c"
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" -j2 \
 KBUILD_BUILD_VERSION=12 'KBUILD_BUILD_TIMESTAMP=Wed Oct 28 23:13:03 CST 2026' Image
