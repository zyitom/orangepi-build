#!/bin/bash
# Build against an already configured matching kernel. No deployment or reboot.
set -euo pipefail
S=$(cd -- "$(dirname -- "$0")" && pwd)
K=$(realpath -- "${1:?configured Linux 6.12.114-hw4 build directory required}")
ROOT=$(cd "$S/../.." && pwd)
CROSS=${CROSS_COMPILE:-$ROOT/toolchains/gcc-arm-11.2-2022.02-x86_64-aarch64-none-linux-gnu/bin/aarch64-none-linux-gnu-}
[ -f "$K/Module.symvers" ]
[ "$(make -s -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" kernelrelease)" = 6.12.114-hw4 ]
for name in rocket rk3588_rng can3588 crypto2 rkvdec7; do
  make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" M="$S/extra/$name" -j2 modules
done
