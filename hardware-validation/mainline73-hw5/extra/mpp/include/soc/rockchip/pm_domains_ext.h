/* SPDX-License-Identifier: GPL-2.0 */
/* MPP offline probe: vendor PMU QoS/idle declarations that mainline
 * include/soc/rockchip/pm_domains.h does not provide. Symbol availability
 * on mainline 6.12 must be resolved in the adaptation design (mainline
 * pm_domains.c does not implement these); this header only makes the
 * dependency explicit for the compile probe. */
#ifndef __SOC_ROCKCHIP_PM_DOMAINS_EXT_H__
#define __SOC_ROCKCHIP_PM_DOMAINS_EXT_H__


int rockchip_pmu_block(void);
void rockchip_pmu_unblock(void);
int rockchip_pmu_pd_on(struct device *dev);
int rockchip_pmu_pd_off(struct device *dev);
bool rockchip_pmu_pd_is_on(struct device *dev);
int rockchip_pmu_idle_request(struct device *dev, bool idle);
int rockchip_save_qos(struct device *dev);
int rockchip_restore_qos(struct device *dev);
void rockchip_dump_pmu(void);

#endif
