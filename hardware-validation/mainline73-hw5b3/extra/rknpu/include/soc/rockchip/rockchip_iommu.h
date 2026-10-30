/* SPDX-License-Identifier: GPL-2.0 */
/*
 * RKNPU mainline-port shim: declarations for the rockchip_iommu bridges
 * exported by the mainline 6.12.114-hw4 kernel (drivers/iommu/rockchip-iommu.c).
 * These are REAL implementations in vmlinux (see System.map); no stubs here.
 * Symbols:
 *   rockchip_iommu_enable / rockchip_iommu_disable / rockchip_iommu_is_enabled
 *   rockchip_iommu_mask_irq   (all EXPORT_SYMBOL_GPL, verified in System.map)
 */
#ifndef __SOC_ROCKCHIP_IOMMU_H
#define __SOC_ROCKCHIP_IOMMU_H

struct device;

int rockchip_iommu_enable(struct device *dev);
int rockchip_iommu_disable(struct device *dev);
bool rockchip_iommu_is_enabled(struct device *dev);
void rockchip_iommu_mask_irq(struct device *dev);

#endif
