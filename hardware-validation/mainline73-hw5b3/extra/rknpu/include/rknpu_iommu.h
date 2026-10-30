/* SPDX-License-Identifier: GPL-2.0 */
#ifndef __LINUX_RKNPU_IOMMU_H
#define __LINUX_RKNPU_IOMMU_H
#include <linux/iommu.h>
#include "rknpu_drv.h"
int rknpu_iommu_dma_map_sg(struct device *, struct scatterlist *, int, enum dma_data_direction, bool);
void rknpu_iommu_dma_unmap_sg(struct device *, struct scatterlist *, int, enum dma_data_direction, bool);
int rknpu_iommu_init_domain(struct rknpu_device *);
int rknpu_iommu_switch_domain(struct rknpu_device *, int);
int rknpu_iommu_domain_get_and_switch(struct rknpu_device *, int);
int rknpu_iommu_domain_put(struct rknpu_device *);
void rknpu_iommu_free_domains(struct rknpu_device *);
#endif
