// SPDX-License-Identifier: GPL-2.0
/* RK3588 native OPP/devfreq port: two measured operating points, real
 * regulator/clock transitions and mandatory thermal cooling. No BSP helpers.
 */
#include <linux/clk.h>
#include <linux/devfreq.h>
#include <linux/devfreq_cooling.h>
#include <linux/pm_opp.h>
#include <linux/regulator/consumer.h>
#include <devfreq/governor.h>
#include "rknpu_drv.h"
#include "rknpu_devfreq.h"

static int npu_status(struct device *dev, struct devfreq_dev_status *stat)
{
 struct rknpu_device *d = dev_get_drvdata(dev);
 stat->current_frequency = d->current_freq;
 stat->busy_time = 0;
 stat->total_time = 1;
 return 0;
}
static int npu_cur_freq(struct device *dev, unsigned long *freq)
{
 struct rknpu_device *d = dev_get_drvdata(dev);
 *freq = d->current_freq;
 return 0;
}
static int npu_target(struct device *dev, unsigned long *freq, u32 flags)
{
 struct rknpu_device *d = dev_get_drvdata(dev);
 struct dev_pm_opp *opp;
 int ret;
 unsigned long volt;
 opp = devfreq_recommended_opp(dev, freq, flags);
 if (IS_ERR(opp))
  return PTR_ERR(opp);
 volt = dev_pm_opp_get_voltage(opp);
 dev_pm_opp_put(opp);
 if ((*freq != 100000000UL && *freq != 200000000UL) || volt != 750000UL)
  return -EINVAL;
 mutex_lock(&d->dvfs_lock);
 ret = dev_pm_opp_set_rate(dev, *freq);
 if (!ret) {
  d->current_freq = *freq;
  d->current_volt = volt;
 }
 mutex_unlock(&d->dvfs_lock);
 return ret;
}
static struct devfreq_dev_profile npu_profile = {
 .polling_ms = 0,
 .target = npu_target,
 .get_dev_status = npu_status,
 .get_cur_freq = npu_cur_freq,
};
static int npu_governor_target(struct devfreq *df, unsigned long *freq)
{
 struct rknpu_device *d = df->data;
 *freq = d->ondemand_freq ? d->ondemand_freq : df->previous_freq;
 return 0;
}
static int npu_governor_event(struct devfreq *df, unsigned int event, void *data)
{
 /* Requests are driven by the RKNN action ioctl and thermal PM QoS. */
 return 0;
}
static struct devfreq_governor npu_governor = {
 .name = "rknpu_ondemand",
 .get_target_freq = npu_governor_target,
 .event_handler = npu_governor_event,
};

int rknpu_devfreq_init(struct rknpu_device *d)
{
 struct device *dev = d->dev;
 const char * const regulators[] = { "rknpu", NULL };
 const char * const clocks[] = { "clk_npu", NULL };
 struct dev_pm_opp_config config = { .regulator_names = regulators, .clk_names = clocks };
 struct dev_pm_opp *opp;
 unsigned long freq;
 int ret, count = 0;
 if (!d->vdd || d->num_clks != 8)
  return -ENODEV;
 ret = devm_pm_opp_set_config(dev, &config);
 if (ret < 0)
  return ret;
 ret = dev_pm_opp_of_add_table(dev);
 if (ret)
  return ret;
 for (freq = 0; ; freq++) {
  opp = dev_pm_opp_find_freq_ceil(dev, &freq);
  if (IS_ERR(opp)) {
   ret = PTR_ERR(opp);
   if (ret == -ERANGE) ret = 0;
   break;
  }
  if ((freq != 100000000UL && freq != 200000000UL) ||
      dev_pm_opp_get_voltage(opp) != 750000UL)
   ret = -EINVAL;
  dev_pm_opp_put(opp);
  if (ret) break;
  count++;
 }
 if (ret || count != 2) {
  ret = ret ? ret : -EINVAL;
  goto remove_opp;
 }
 ret = dev_pm_opp_set_rate(dev, 200000000UL);
 if (ret)
  goto remove_opp;
 d->current_freq = clk_get_rate(d->clks[0].clk);
 d->current_volt = regulator_get_voltage(d->vdd);
 if (d->current_freq != 200000000UL || d->current_volt != 750000UL) {
  ret = -ERANGE;
  goto remove_opp;
 }
 d->ondemand_freq = d->current_freq;
 npu_profile.initial_freq = d->current_freq;
 ret = devfreq_add_governor(&npu_governor);
 if (ret)
  goto remove_opp;
 d->devfreq = devm_devfreq_add_device(dev, &npu_profile, npu_governor.name, d);
 if (IS_ERR(d->devfreq)) {
  ret = PTR_ERR(d->devfreq);
  d->devfreq = NULL;
  goto remove_governor;
 }
 d->devfreq_cooling = of_devfreq_cooling_register(dev->of_node, d->devfreq);
 if (IS_ERR(d->devfreq_cooling)) {
  ret = PTR_ERR(d->devfreq_cooling);
  d->devfreq_cooling = NULL;
  devm_devfreq_remove_device(dev, d->devfreq);
  d->devfreq = NULL;
  goto remove_governor;
 }
 return 0;
remove_governor:
 devfreq_remove_governor(&npu_governor);
remove_opp:
 dev_pm_opp_of_remove_table(dev);
 return ret;
}

int rknpu_devfreq_runtime_suspend(struct device *dev)
{
 struct rknpu_device *d = dev_get_drvdata(dev);
 /* Clock and domains are disabled by the surrounding real power-off path.
  * Keep a thermal-selected 100 MHz OPP intact while idle; no forced 200 MHz.
  */
 if (d->devfreq && d->current_freq != 100000000UL && d->current_freq != 200000000UL)
  return -ERANGE;
 return 0;
}
int rknpu_devfreq_runtime_resume(struct device *dev)
{
 struct rknpu_device *d = dev_get_drvdata(dev);
 if (!d->devfreq)
  return 0; /* Initial resume precedes OPP initialization in the BSP probe. */
 return clk_set_rate(d->clks[0].clk, d->current_freq);
}
void rknpu_devfreq_remove(struct rknpu_device *d)
{
 if (d->devfreq_cooling) {
  devfreq_cooling_unregister(d->devfreq_cooling);
  d->devfreq_cooling = NULL;
 }
 if (d->devfreq) {
  devm_devfreq_remove_device(d->dev, d->devfreq);
  d->devfreq = NULL;
  devfreq_remove_governor(&npu_governor);
 }
 dev_pm_opp_of_remove_table(d->dev);
}
void rknpu_devfreq_lock(struct rknpu_device *d)
{
 mutex_lock(&d->dvfs_lock);
}
void rknpu_devfreq_unlock(struct rknpu_device *d)
{
 mutex_unlock(&d->dvfs_lock);
}
