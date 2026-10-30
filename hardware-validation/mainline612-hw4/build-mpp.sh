#!/bin/bash
# Build only. The baseline #8 kernel has the same release but lacks the exports.
set -euo pipefail
S=$(cd -- "$(dirname -- "$0")" && pwd)
K=$(realpath -- "${1:?configured and built hw4 bridge kernel directory required}")
ROOT=$(cd "$S/../.." && pwd)
CROSS=${CROSS_COMPILE:-$ROOT/toolchains/gcc-arm-11.2-2022.02-x86_64-aarch64-none-linux-gnu/bin/aarch64-none-linux-gnu-}
[ -f "$K/Module.symvers" ]
[ -f "$K/vmlinux.symvers" ]
[ "$(make -s -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" kernelrelease)" = 6.12.114-hw4 ]
python3 - "$K/vmlinux.symvers" "$S/extra/mpp/bridge.symvers" <<'PY'
import pathlib,sys
required={'rockchip_pmu_idle_request','rockchip_iommu_disable','rockchip_iommu_enable','rockchip_iommu_mask_irq'}
lines=[line for line in pathlib.Path(sys.argv[1]).read_text().splitlines() if len(line.split())>=4 and line.split()[1] in required]
assert {line.split()[1] for line in lines}==required,'Build the genuine bridge exports in vmlinux first'
assert all(line.split()[2:4]==['vmlinux','EXPORT_SYMBOL_GPL'] for line in lines)
pathlib.Path(sys.argv[2]).write_text('\n'.join(lines)+'\n')
PY
make -C "$K" ARCH=arm64 CROSS_COMPILE="$CROSS" M="$S/extra/mpp" \
 KBUILD_EXTRA_SYMBOLS="$S/extra/mpp/bridge.symvers" \
 CONFIG_ROCKCHIP_MPP_SERVICE=m CONFIG_ROCKCHIP_MPP_RKVENC2=y CONFIG_ROCKCHIP_MPP_JPGDEC=y CONFIG_ROCKCHIP_MPP_IEP2=y -j2 modules
