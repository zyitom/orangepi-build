#!/bin/bash
# Offline build only. Does not install files, load modules, select boot or reboot.
set -euo pipefail
S=$(cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(cd "$S/../.." && pwd)
K=$(realpath -- "${1:?pass a clean official Linux7.3 directory, patch/configure it using README first}")
CROSS=${CROSS_COMPILE:-$ROOT/toolchains/gcc-arm-11.2-2022.02-x86_64-aarch64-none-linux-gnu/bin/aarch64-none-linux-gnu-}
[ "$(make -s -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" kernelrelease)" = 7.3.0-hw5b ]
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" KBUILD_BUILD_VERSION=2 -j2 Image modules
[ -s "$K/Module.symvers" ]
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" M="$S/extra/rknpu" -j2 modules \
 CONFIG_ROCKCHIP_RKNPU=m CONFIG_ROCKCHIP_RKNPU_DRM_GEM=y CONFIG_ROCKCHIP_RKNPU_FENCE=y \
 CONFIG_ROCKCHIP_RKNPU_DEBUG_FS=y CONFIG_ROCKCHIP_RKNPU_DMA_HEAP=n CONFIG_ROCKCHIP_RKNPU_SRAM=n
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" M="$S/extra/rga3" -j2 modules \
 CONFIG_ROCKCHIP_MULTI_RGA=m CONFIG_ROCKCHIP_RGA_ASYNC=y
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" M="$S/extra/mpp" -j2 modules \
 CONFIG_ROCKCHIP_MPP_SERVICE=m CONFIG_ROCKCHIP_MPP_RKVENC2=y \
 CONFIG_ROCKCHIP_MPP_JPGDEC=y CONFIG_ROCKCHIP_MPP_IEP2=y
for name in crypto2 rkvdec7; do
 make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" M="$S/extra/$name" -j2 modules
done
