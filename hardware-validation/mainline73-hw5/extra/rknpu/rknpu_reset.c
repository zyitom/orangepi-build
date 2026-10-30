// SPDX-License-Identifier: GPL-2.0
/*
 * Copyright (C) Rockchip Electronics Co., Ltd.
 * Author: Felix Zeng <felix.zeng@rock-chips.com>
 */

#include <linux/delay.h>
#include <linux/iommu.h>
#include <soc/rockchip/rockchip_iommu.h>

#include "rknpu_reset.h"

#ifndef FPGA_PLATFORM
static inline struct reset_control *rknpu_reset_control_get(struct device *dev,
							    const char *name)
{
	struct reset_control *rst = NULL;

	rst = devm_reset_control_get(dev, name);
	if (IS_ERR(rst))
		LOG_DEV_ERROR(dev,
			      "failed to get rknpu reset control: %s, %ld\n",
			      name, PTR_ERR(rst));

	return rst;
}
#endif

int rknpu_reset_get(struct rknpu_device *rknpu_dev)
{
#ifndef FPGA_PLATFORM
	int i = 0;
	int num_srsts = 0;

	num_srsts = of_count_phandle_with_args(rknpu_dev->dev->of_node,
					       "resets", "#reset-cells");
	if (num_srsts <= 0) {
		LOG_DEV_ERROR(rknpu_dev->dev,
			      "failed to get rknpu resets from dtb\n");
		return num_srsts;
	}

	rknpu_dev->srsts = devm_kcalloc(rknpu_dev->dev, num_srsts,
					sizeof(*rknpu_dev->srsts), GFP_KERNEL);
	if (!rknpu_dev->srsts)
		return -ENOMEM;

	for (i = 0; i < num_srsts; ++i) {
		rknpu_dev->srsts[i] = devm_reset_control_get_exclusive_by_index(
			rknpu_dev->dev, i);
		if (IS_ERR(rknpu_dev->srsts[i])) {
			rknpu_dev->num_srsts = i;
			return PTR_ERR(rknpu_dev->srsts[i]);
		}
	}

	rknpu_dev->num_srsts = num_srsts;

	return num_srsts;
#endif

	return 0;
}

#ifndef FPGA_PLATFORM
static int rknpu_reset_assert(struct reset_control *rst)
{
	int ret = -EINVAL;

	if (!rst)
		return -EINVAL;

	ret = reset_control_assert(rst);
	if (ret < 0) {
		LOG_ERROR("failed to assert rknpu reset: %d\n", ret);
		return ret;
	}

	return 0;
}

static int rknpu_reset_deassert(struct reset_control *rst)
{
	int ret = -EINVAL;

	if (!rst)
		return -EINVAL;

	ret = reset_control_deassert(rst);
	if (ret < 0) {
		LOG_ERROR("failed to deassert rknpu reset: %d\n", ret);
		return ret;
	}

	return 0;
}
#endif

int rknpu_soft_reset(struct rknpu_device *d)
{
 int ret = 0, i;
 if (d->bypass_soft_reset || d->native_reset_failed)
  return -EIO;
 if (!mutex_trylock(&d->reset_lock))
  return -EBUSY;
 d->soft_reseting = true;
 for (i = 0; i < d->config->num_irqs; i++)
  wake_up(&d->subcore_datas[i].job_done_wq);
 /* The default DMA domain belongs to IOMMU core. Detach/attach of that
  * same domain can be a no-op on native Linux and does not restore the
  * hardware registers after an NPU reset. Use the real provider bridge. */
 ret = rockchip_iommu_disable(d->dev);
 if (ret)
  goto out;
 for (i = 0; i < d->num_srsts; i++) {
  ret = rknpu_reset_assert(d->srsts[i]);
  if (ret) goto out;
 }
 udelay(10);
 for (i = 0; i < d->num_srsts; i++) {
  ret = rknpu_reset_deassert(d->srsts[i]);
  if (ret) goto out;
 }
 udelay(10);
 ret = rockchip_iommu_enable(d->dev);
 if (ret)
  goto out;
 if (d->config->state_init)
  d->config->state_init(d);
out:
 if (ret) {
  d->native_reset_failed = true;
  dev_err(d->dev, "NPU/IOMMU reset failed: %d; rejecting new jobs\n", ret);
 }
 d->soft_reseting = false;
 mutex_unlock(&d->reset_lock);
 return ret;
}
