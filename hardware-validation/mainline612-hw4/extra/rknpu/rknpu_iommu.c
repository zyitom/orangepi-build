// SPDX-License-Identifier: GPL-2.0
/* Native Linux DMA-domain port. No private iommu_group/iova_cookie layouts.
 * This profile owns the real default DMA domain (id 0); extra private domains
 * are rejected explicitly. All mappings and cache synchronization are real.
 */
#include <linux/dma-mapping.h>
#include <linux/scatterlist.h>
#include "rknpu_iommu.h"

int rknpu_iommu_dma_map_sg(struct device *dev, struct scatterlist *sg,
                         int nents, enum dma_data_direction dir,
                         bool iova_aligned)
{
 struct scatterlist *s;
 dma_addr_t next = 0;
 int mapped, i;
 /* Alignment is chosen by the native DMA allocator; the optional BSP
  * limit-alignment hint cannot weaken the DMA API's alignment guarantees. */
 mapped = dma_map_sg(dev, sg, nents, dir);
 if (!mapped)
  return 0;
 for_each_sg(sg, s, mapped, i) {
  if (i && sg_dma_address(s) != next) {
   dev_err(dev, "NPU DMA mapping is not contiguous in IOVA\n");
   dma_unmap_sg(dev, sg, nents, dir);
   return 0;
  }
  next = sg_dma_address(s) + sg_dma_len(s);
 }
 return mapped;
}

void rknpu_iommu_dma_unmap_sg(struct device *dev, struct scatterlist *sg,
                            int nents, enum dma_data_direction dir,
                            bool iova_aligned)
{
 dma_unmap_sg(dev, sg, nents, dir);
}

int rknpu_iommu_init_domain(struct rknpu_device *d)
{
 struct iommu_domain *domain = iommu_get_domain_for_dev(d->dev);
 if (!domain || !(domain->type & __IOMMU_DOMAIN_DMA_API))
  return -ENODEV;
 d->iommu_domains[0] = domain;
 d->iommu_domain_id = 0;
 d->iommu_domain_num = 1;
 return 0;
}

int rknpu_iommu_switch_domain(struct rknpu_device *d, int domain_id)
{
 if (domain_id != 0)
  return -EOPNOTSUPP;
 if (!d->iommu_en || !d->iommu_domains[0] ||
     iommu_get_domain_for_dev(d->dev) != d->iommu_domains[0])
  return -ENODEV;
 return 0;
}

int rknpu_iommu_domain_get_and_switch(struct rknpu_device *d, int domain_id)
{
 int ret;
 mutex_lock(&d->domain_lock);
 ret = rknpu_iommu_switch_domain(d, domain_id);
 if (!ret)
  atomic_inc(&d->iommu_domain_refcount);
 mutex_unlock(&d->domain_lock);
 return ret;
}

int rknpu_iommu_domain_put(struct rknpu_device *d)
{
 if (WARN_ON(atomic_dec_return(&d->iommu_domain_refcount) < 0))
  return -EINVAL;
 return 0;
}

void rknpu_iommu_free_domains(struct rknpu_device *d)
{
 /* The default domain belongs to IOMMU core, not this module. */
 WARN_ON(atomic_read(&d->iommu_domain_refcount));
}
