#!/bin/bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
K=${KERNEL_BUILD_DIR:?prepared native6.12.114-hw4 kernel with real RKNPU IOMMU bridge required}
CROSS=${CROSS_COMPILE:?aarch64 cross compiler prefix required}
grep -qw rockchip_iommu_is_enabled "$K/Module.symvers"
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" M="$ROOT/extra/rknpu" CONFIG_ROCKCHIP_RKNPU=m CONFIG_ROCKCHIP_RKNPU_DRM_GEM=y CONFIG_ROCKCHIP_RKNPU_FENCE=y CONFIG_ROCKCHIP_RKNPU_DEBUG_FS=y CONFIG_ROCKCHIP_RKNPU_DMA_HEAP=n CONFIG_ROCKCHIP_RKNPU_SRAM=n -j2 modules
