#!/bin/bash
# Build the single-core-at-a-time vendor RGA3 port; no installation or reboot.
set -euo pipefail
S=$(cd -- "$(dirname -- "$0")" && pwd)
K=$(realpath -- "${1:?configured and built Linux 6.12.114-hw4 directory required}")
ROOT=$(cd "$S/../.." && pwd)
CROSS=${CROSS_COMPILE:-$ROOT/toolchains/gcc-arm-11.2-2022.02-x86_64-aarch64-none-linux-gnu/bin/aarch64-none-linux-gnu-}
[ -f "$K/Module.symvers" ]
[ "$(make -s -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" kernelrelease)" = 6.12.114-hw4 ]
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" M="$S/extra/rga3" \
 CONFIG_ROCKCHIP_MULTI_RGA=m CONFIG_ROCKCHIP_RGA_ASYNC=y -j2 modules
