#!/usr/bin/env bash
# gen-port-612.sh —— 在 IgH stable-1.6 源码树内生成 RK35xx 原生 stmmac/dwmac-rk
# EtherCAT 驱动的 **6.12 主线**版本（产出目录 src612/，不触碰 6.1 的 src/）。
#
# 与 gen-port.sh（6.1 BSP 路线）的差异：
#   * core  = 树内官方 stable-1.6 的 *-6.12-ethercat.*（IgH update.sh 产物，
#             基线是 IgH 打包时的 6.12 小版本）。先 diff *-6.12-orig 与主线
#             6.12.114 的同名文件，不一致者把 "orig→ethercat" 变换补丁重放
#             到 6.12.114 源文件上（保持与实际内核小版本逐字对齐）。
#   * glue  = 主线 6.12.114 的 dwmac-rk.c / stmmac_platform.c 直接做机械变换
#             （include 改名、dvr_probe→ec 变体、驱动名 rk_gmac-dwmac-ec、
#             去 EXPORT、dwmac-rk 的 module init/exit + tool 接线）——
#             不走 BSP 厂商增量：MAC 由 DTS mac-address 写死（见
#             PLAN-OPI5-MAINLINE612.md §五.3），vendor 的 tx-dma-size/
#             flow-ctrl/pclk_mac 增量只在 vendor DTS 下需要。
#   * tool  = BSP 的 dwmac-rk-tool 原样带过来（主线无此文件），仅改 include。
#   * 单模块 ec_dwmac_rockchip.ko，全部内部链接零 EXPORT（同 6.1 路线）。
#   * ecdev_open 延迟 100ms（与 6.1 相同的 python 变换，锚点在 6.12 core 里
#             逐字存在，见下方 asserts）。
#
# 用法：K612=/path/to/linux-6.12.114 ./gen-port-612.sh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
SRC_TARBALL="$ROOT/igh-stable-1.6.tar.gz"
K612="${K612:-$ROOT/../output/mainline612/linux-6.12.114}"
ST612="$K612/drivers/net/ethernet/stmicro/stmmac"
WORK="$ROOT/src612"
DEV="$WORK/devices/stmmac"

[ -f "$SRC_TARBALL" ] || { echo "ERROR: $SRC_TARBALL 不存在" >&2; exit 1; }
[ -f "$ST612/stmmac_main.c" ] || { echo "ERROR: 6.12 树不完整: $ST612" >&2; exit 1; }

echo "== 0) 恢复 pristine IgH stable-1.6 到 src612/ =="
rm -rf "$WORK"
tar xzf "$SRC_TARBALL" -C "$ROOT"
mv "$ROOT"/ethercat-stable-1.6-* "$WORK"
mkdir -p "$ROOT/patches-612"

echo "== 1) core：把 orig→ethercat 变换重放到主线 6.12.114（基线对齐） =="
regen() {  # regen <base name>，如 stmmac_main.c / common.h
    local base="$1" stem ext orig ec trans
    stem="${base%.*}"; ext="${base##*.}"
    orig="$DEV/$stem-6.12-orig.$ext"
    ec="$DEV/$stem-6.12-ethercat.$ext"
    trans="$ROOT/patches-612/trans-$stem-6.12.$ext.patch"
    if diff -q "$orig" "$ST612/$base" >/dev/null 2>&1; then
        return 0   # IgH 基线与本小版本一致，archive 的 ethercat 直接可用
    fi
    diff -u --label "a/$base" --label "b/$base" "$orig" "$ec" > "$trans" || true
    # 变换补丁重放到 6.12.114 源文件上
    cp "$ST612/$base" "$ec"
    if ! patch --quiet "$ec" < "$trans"; then
        echo "ERROR: 变换补丁重放失败: $base（.rej 留在原处，需手工合并）" >&2
        exit 1
    fi
    echo "   重放: $base"
}
for f in "$DEV"/*-6.12-orig.*; do
    name="$(basename "$f")"           # 例 stmmac_main-6.12-orig.c
    stem="${name%-6.12-orig.*}"       # 例 stmmac_main
    ext="${name##*.}"                 # 例 c 或 h
    # dwmac-intel/stmmac_pci 是 x86 PCI 变体，不在 ec_dwmac_rockchip 对象表里，
    # 6.12.114 与 IgH 基线的漂移不影响本模块，跳过重放（保留 archive 原文件）。
    case "$stem" in dwmac-intel|stmmac_pci) continue ;; esac
    regen "$stem.$ext"
done

echo "== 2) glue：主线 6.12.114 dwmac-rk / stmmac_platform 机械变换 =="
cp "$ST612/dwmac-rk.c"        "$DEV/dwmac-rk-6.12-ethercat.c"
cp "$ST612/stmmac_platform.c" "$DEV/stmmac_platform-6.12-ethercat.c"
cp "$ST612/stmmac_platform.h" "$DEV/stmmac_platform-6.12-ethercat.h"
# tool 是 BSP 专有文件（主线树里没有），从 6.1 移植树原样带来，仅改 include
cp "$ROOT/src/devices/stmmac/dwmac-rk-tool-6.1-ethercat.c" "$DEV/dwmac-rk-tool-6.12-ethercat.c"
cp "$ROOT/src/devices/stmmac/dwmac-rk-tool-6.1-ethercat.h" "$DEV/dwmac-rk-tool-6.12-ethercat.h"

# 2a) include 指向 ethercat 头（tool 文件来自 6.1 移植树，带版本号的 include 一并重写）
sed -i \
    -e 's|#include "stmmac.h"|#include "stmmac-6.12-ethercat.h"|g' \
    -e 's|#include "stmmac-6\.1-ethercat\.h"|#include "stmmac-6.12-ethercat.h"|g' \
    -e 's|#include "stmmac_platform.h"|#include "stmmac_platform-6.12-ethercat.h"|g' \
    -e 's|#include "dwmac-rk-tool.h"|#include "dwmac-rk-tool-6.12-ethercat.h"|g' \
    -e 's|#include "dwmac-rk-tool-6\.1-ethercat\.h"|#include "dwmac-rk-tool-6.12-ethercat.h"|g' \
    -e 's|#include "dwmac1000.h"|#include "dwmac1000-6.12-ethercat.h"|g' \
    -e 's|#include "dwmac1000-6\.1-ethercat\.h"|#include "dwmac1000-6.12-ethercat.h"|g' \
    -e 's|#include "dwmac_dma.h"|#include "dwmac_dma-6.12-ethercat.h"|g' \
    -e 's|#include "dwmac_dma-6\.1-ethercat\.h"|#include "dwmac_dma-6.12-ethercat.h"|g' \
    "$DEV/dwmac-rk-tool-6.12-ethercat.c" \
    "$DEV/dwmac-rk-tool-6.12-ethercat.h" \
    "$DEV/stmmac_platform-6.12-ethercat.c" \
    "$DEV/stmmac_platform-6.12-ethercat.h" \
    "$DEV/dwmac-rk-6.12-ethercat.c"
# 2b) 调用改接 ethercat 变体（core 侧已改名）
sed -i \
    -e 's/\bstmmac_dvr_probe\b/stmmac_ec_dvr_probe/g' \
    -e 's/\bstmmac_dvr_remove\b/stmmac_ec_dvr_remove/g' \
    -e 's/\bstmmac_bus_clks_config\b/ec_stmmac_bus_clks_config/g' \
    "$DEV/dwmac-rk-6.12-ethercat.c" \
    "$DEV/stmmac_platform-6.12-ethercat.c"
# 2c) 驱动名避开内核内置 rk_gmac-dwmac（同名注册失败）
sed -i 's/\.name[[:space:]]*= *"rk_gmac-dwmac"/.name           = "rk_gmac-dwmac-ec"/' \
    "$DEV/dwmac-rk-6.12-ethercat.c"
# 2d) STMMAC_RESOURCE_NAME → "stmmaceth"（DT clock con_id 还原，6.1 的坑 1）
sed -i 's/\bSTMMAC_RESOURCE_NAME\b/"stmmaceth"/g' \
    "$DEV/stmmac_platform-6.12-ethercat.c"
# 2e) 单模块：去全部 EXPORT_SYMBOL
sed -i '/^EXPORT_SYMBOL/d' \
    "$DEV/dwmac-rk-6.12-ethercat.c" \
    "$DEV/dwmac-rk-tool-6.12-ethercat.c" \
    "$DEV/stmmac_platform-6.12-ethercat.c"
# 2f) BSP 专有头：主线无 vendor storage；tool 并不调用它（MAC 走 DTS mac-address）
sed -i '/rk_vendor_storage\.h/d' "$DEV/dwmac-rk-tool-6.12-ethercat.c"
# 2g) tool 的 6.1→6.12 API 迁移（编译错误驱动，2026-10-24 首次移植记录）：
#     - CONFIG_DWMAC_ROCKCHIP_TOOL/_RK_AUTO_DELAYLINE 在主线 config 不存在，
#       头文件 stub 与 tool 实体会双定义 → 都改成 #if 1
#     - fix_mac_speed 增 mode 形参（phylink MLO_AN，RGMII 路径忽略，传 0）
#     - desc->tx/rx_status 去掉 net_device_stats 形参（6.12 起）
#     - enable_dma_transmission 增 queue 形参；dma->init 去 chan 形参
#     - of_device_is_compatible 需 <linux/of.h>
sed -i \
    -e 's/#ifdef CONFIG_DWMAC_ROCKCHIP_TOOL/#if 1/' \
    -e 's/#ifdef CONFIG_DWMAC_RK_AUTO_DELAYLINE/#if 1/' \
    "$DEV/dwmac-rk-tool-6.12-ethercat.h"
sed -i \
    -e 's|#include "dwmac-rk-tool-6.12-ethercat.h"|#include "dwmac-rk-tool-6.12-ethercat.h"\n#include <linux/of.h>|' \
    -e 's/priv->plat->fix_mac_speed(priv->plat->bsp_priv, speed);/priv->plat->fix_mac_speed(priv->plat->bsp_priv, speed, 0);/g' \
    -e 's/stmmac_enable_dma_transmission(priv, priv->ioaddr);/stmmac_enable_dma_transmission(priv, priv->ioaddr, 0);/' \
    -e 's/stmmac_dma_init(priv, priv->ioaddr, priv->plat->dma_cfg, 0);/stmmac_dma_init(priv, priv->ioaddr, priv->plat->dma_cfg);/' \
    "$DEV/dwmac-rk-tool-6.12-ethercat.c"
python3 - "$DEV" <<'PYEOF'
import sys, pathlib
dev = pathlib.Path(sys.argv[1])
p = dev / "dwmac-rk-tool-6.12-ethercat.c"
t = p.read_text()
old = """	tx_status = priv->hw->desc->tx_status(&priv->dev->stats,
					      &priv->xstats, txp,
					      priv->ioaddr);"""
new = """	tx_status = priv->hw->desc->tx_status(&priv->xstats, txp,
					      priv->ioaddr);"""
assert old in t, "tool tx_status call shape changed"
t = t.replace(old, new, 1)
old = """	rx_status = priv->hw->desc->rx_status(&priv->dev->stats,
					      &priv->xstats, rxp);"""
new = """	rx_status = priv->hw->desc->rx_status(&priv->xstats, rxp);"""
assert old in t, "tool rx_status call shape changed"
t = t.replace(old, new, 1)

# tool 私有寄存器宏加前缀（6.12 头文件里有同名宏且值不同，避免污染）
old = """#define DMA_CHAN_BASE_ADDR	0x00001100
#define DMA_CHAN_BASE_OFFSET	0x80
#define DMA_CHANX_BASE_ADDR(x)	(DMA_CHAN_BASE_ADDR + \\
				((x) * DMA_CHAN_BASE_OFFSET))
#define DMA_CHAN_TX_CONTROL(x)	(DMA_CHANX_BASE_ADDR(x) + 0x4)
#define DMA_CHAN_STATUS(x)	(DMA_CHANX_BASE_ADDR(x) + 0x60)
#define DMA_CHAN_STATUS_ERI	BIT(11)
#define DMA_CHAN_STATUS_ETI	BIT(10)"""
new = """/* 工具私有寄存器宏，加 RKTOOL_ 前缀避免与 6.12 头文件同名宏冲突 */
#define RKTOOL_DMA_CHAN_BASE_ADDR	0x00001100
#define RKTOOL_DMA_CHAN_BASE_OFFSET	0x80
#define RKTOOL_DMA_CHANX_BASE_ADDR(x)	(RKTOOL_DMA_CHAN_BASE_ADDR + \\
				((x) * RKTOOL_DMA_CHAN_BASE_OFFSET))
#define RKTOOL_DMA_CHAN_TX_CONTROL(x)	(RKTOOL_DMA_CHANX_BASE_ADDR(x) + 0x4)
#define RKTOOL_DMA_CHAN_STATUS(x)	(RKTOOL_DMA_CHANX_BASE_ADDR(x) + 0x60)
#define RKTOOL_DMA_CHAN_STATUS_ERI	BIT(11)
#define RKTOOL_DMA_CHAN_STATUS_ETI	BIT(10)"""
assert old in t, "tool DMA_CHAN macro block shape changed"
t = t.replace(old, new, 1)
t = t.replace("DMA_CHAN_TX_CONTROL(", "RKTOOL_DMA_CHAN_TX_CONTROL(")
t = t.replace("DMA_CHAN_STATUS_ERI", "RKTOOL_DMA_CHAN_STATUS_ERI")
t = t.replace("DMA_CHAN_STATUS_ETI", "RKTOOL_DMA_CHAN_STATUS_ETI")
t = t.replace("DMA_CHAN_STATUS(0)", "RKTOOL_DMA_CHAN_STATUS(0)")
t = t.replace("RKTOOL_RKTOOL_", "RKTOOL_")   # 块内已带前缀，防双重替换
p.write_text(t)

# dwmac-rk 胶水补 tool 需要的三个助手（BSP 自带、主线没有）
p = dev / "dwmac-rk-6.12-ethercat.c"
t = p.read_text()
anchor = 'static int rk_gmac_probe(struct platform_device *pdev)'
helpers = '''/* --- tool 接线所需的三个小助手（BSP 版本自带，主线没有） --- */
void dwmac_rk_set_rgmii_delayline(struct stmmac_priv *priv,
				  int tx_delay, int rx_delay)
{
	struct rk_priv_data *bsp_priv = priv->plat->bsp_priv;

	if (bsp_priv->ops->set_to_rgmii) {
		bsp_priv->ops->set_to_rgmii(bsp_priv, tx_delay, rx_delay);
		bsp_priv->tx_delay = tx_delay;
		bsp_priv->rx_delay = rx_delay;
	}
}

void dwmac_rk_get_rgmii_delayline(struct stmmac_priv *priv,
				  int *tx_delay, int *rx_delay)
{
	struct rk_priv_data *bsp_priv = priv->plat->bsp_priv;

	if (!bsp_priv->ops->set_to_rgmii)
		return;

	*tx_delay = bsp_priv->tx_delay;
	*rx_delay = bsp_priv->rx_delay;
}

int dwmac_rk_get_phy_interface(struct stmmac_priv *priv)
{
	struct rk_priv_data *bsp_priv = priv->plat->bsp_priv;

	return bsp_priv->phy_iface;
}

'''
assert t.count(anchor) == 1, "rk_gmac_probe anchor not unique"
t = t.replace(anchor, helpers + anchor, 1)
p.write_text(t)
print("   tool/dwmac-rk 6.12 API 迁移 OK")
PYEOF

echo "== 3) module init/exit + tool 接线 + ecdev_open 延迟化 =="
python3 - "$DEV" <<'PYEOF'
import sys, pathlib

dev = pathlib.Path(sys.argv[1])

# ---- dwmac-rk-6.12-ethercat.c ----
p = dev / "dwmac-rk-6.12-ethercat.c"
t = p.read_text()

# 3a) tool 头接线（主线 dwmac-rk 没有这一行）
old = '#include "stmmac_platform-6.12-ethercat.h"'
new = old + '\n#include "dwmac-rk-tool-6.12-ethercat.h"'
assert t.count(old) == 1, "anchor platform include not unique in dwmac-rk"
t = t.replace(old, new, 1)

# 3b) probe：dvr_probe 成功后建 loopback sysfs（照 BSP 6.1 形态）
old = """	ret = stmmac_ec_dvr_probe(&pdev->dev, plat_dat, &stmmac_res);
	if (ret)
		goto err_gmac_powerdown;

	return 0;
"""
new = """	ret = stmmac_ec_dvr_probe(&pdev->dev, plat_dat, &stmmac_res);
	if (ret)
		goto err_gmac_powerdown;

	ret = dwmac_rk_create_loopback_sysfs(&pdev->dev);
	if (ret)
		goto err_gmac_powerdown;

	return 0;
"""
assert old in t, "anchor probe end not found in dwmac-rk"
t = t.replace(old, new, 1)

# 3c) remove：补 loopback sysfs 清理
old = """	stmmac_ec_dvr_remove(&pdev->dev);

	rk_gmac_powerdown(bsp_priv);
}"""
new = """	stmmac_ec_dvr_remove(&pdev->dev);

	rk_gmac_powerdown(bsp_priv);
	dwmac_rk_remove_loopback_sysfs(&pdev->dev);
}"""
assert old in t, "anchor remove not found in dwmac-rk"
t = t.replace(old, new, 1)

# 3d) module_platform_driver → init/exit（先 stmmac_init 再注册，同 6.1）
old = "module_platform_driver(rk_gmac_dwmac_driver);"
new = """static int __init ec_dwmac_rk_init_module(void)
{
	int ret = stmmac_init();

	if (ret)
		return ret;

	ret = platform_driver_register(&rk_gmac_dwmac_driver);
	if (ret)
		stmmac_exit();

	return ret;
}

static void __exit ec_dwmac_rk_exit_module(void)
{
	platform_driver_unregister(&rk_gmac_dwmac_driver);
	stmmac_exit();
}

module_init(ec_dwmac_rk_init_module);
module_exit(ec_dwmac_rk_exit_module);"""
assert old in t, "anchor module_platform_driver not found"
t = t.replace(old, new, 1)
t = t.replace('MODULE_DESCRIPTION("Rockchip RK3288/GRF specific glue layer");',
              'MODULE_DESCRIPTION("Rockchip DWMAC glue layer (IgH EtherCAT native, 6.12)");', 1)
p.write_text(t)

# ---- stmmac-6.12-ethercat.h: 延迟 open 的 priv 字段 ----
p = dev / "stmmac-6.12-ethercat.h"
t = p.read_text()
old = "\tbool ecdev_initialized;"
new = "\tbool ecdev_initialized;\n\n\t/* 延迟 native open：platform probe 上下文不能直接 ecdev_open。 */\n\tstruct delayed_work ec_open_work;\n\tbool ecdev_opened;"
assert t.count(old) == 1, "anchor ecdev_initialized not unique in stmmac.h"
t = t.replace(old, new, 1)
p.write_text(t)

# ---- stmmac_main-6.12-ethercat.c: deferred open（同 6.1 的 4 个锚点）----
p = dev / "stmmac_main-6.12-ethercat.c"
t = p.read_text()

old = "\tpriv->ecdev_ = ecdev_offer(ndev, ec_poll, THIS_MODULE);\n\tpriv->ecdev_initialized = true;"
new = old + "\n\tpriv->ecdev_opened = false;"
assert t.count(old) == 1, "anchor ecdev_offer not unique"
t = t.replace(old, new, 1)

old = """	pm_runtime_put(device);
	if (get_ecdev(priv)) {
		init_irq_work(&priv->ec_watchdog_kicker, ec_kick_watchdog);
		ret = ecdev_open(get_ecdev(priv));
		if (ret) {
			ecdev_withdraw(get_ecdev(priv));
			goto error_netdev_register;
		}
	}
"""
new = """	pm_runtime_put(device);
	if (get_ecdev(priv)) {
		init_irq_work(&priv->ec_watchdog_kicker, ec_kick_watchdog);
		/* RK 胶水要在 probe 完成后才算就绪（时钟/GRF/powerup），且
		 * 不能在 probe 上下文里拉起主站栈：延迟到 work 里 open。 */
		INIT_DELAYED_WORK(&priv->ec_open_work, stmmac_ec_open_work);
		schedule_delayed_work(&priv->ec_open_work, msecs_to_jiffies(100));
	}
"""
assert old in t, "anchor probe-end ecdev_open not found"
t = t.replace(old, new, 1)

old = "static const struct net_device_ops stmmac_netdev_ops = {"
new = """static void stmmac_ec_open_work(struct work_struct *work)
{
	struct stmmac_priv *priv = container_of(to_delayed_work(work),
			struct stmmac_priv, ec_open_work);
	int ret;

	ret = ecdev_open(get_ecdev(priv));
	if (ret) {
		dev_err(priv->device, "deferred EtherCAT device open failed: %d\\n",
			ret);
		return;
	}

	priv->ecdev_opened = true;
	dev_info(priv->device, "deferred EtherCAT device open completed\\n");
}

static const struct net_device_ops stmmac_netdev_ops = {"""
assert t.count(old) == 1, "anchor netdev_ops not unique"
t = t.replace(old, new, 1)

old = """	if (get_ecdev(priv)) {
		ecdev_close(get_ecdev(priv));
		irq_work_sync(&priv->ec_watchdog_kicker);
		ecdev_withdraw(get_ecdev(priv));
		priv->ecdev_ = NULL;
		priv->ecdev_initialized = false;
	} else {"""
new = """	if (get_ecdev(priv)) {
		cancel_delayed_work_sync(&priv->ec_open_work);
		if (priv->ecdev_opened) {
			ecdev_close(get_ecdev(priv));
			irq_work_sync(&priv->ec_watchdog_kicker);
		}
		ecdev_withdraw(get_ecdev(priv));
		priv->ecdev_ = NULL;
		priv->ecdev_initialized = false;
	} else {"""
assert old in t, "anchor remove ecdev_close not found"
t = t.replace(old, new, 1)
p.write_text(t)
print("   python transforms OK")

# ---- Kbuild.in: --enable-dwmac-rk 单模块目标 ----
p = dev / "Kbuild.in"
t = p.read_text()
old = """ifeq (@ENABLE_STMMACPCI@,1)
	obj-m += ec_stmmac-pci.o
	ec_stmmac-pci-objs := \\
		$(EC_STMMAC_OBJS) \\
		stmmac_pci-@KERNEL_STMMAC@-ethercat.o
endif
endif"""
new = """ifeq (@ENABLE_STMMACPCI@,1)
	obj-m += ec_stmmac-pci.o
	ec_stmmac-pci-objs := \\
		$(EC_STMMAC_OBJS) \\
		stmmac_pci-@KERNEL_STMMAC@-ethercat.o
endif

# Rockchip 平台入口：core + platform(DT 解析) + dwmac-rk 胶水 + tool
# 链成单个模块，全部内部链接，不新增任何 EXPORT_SYMBOL。
ifeq (@ENABLE_DWMACROCKCHIP@,1)
	obj-m += ec_dwmac_rockchip.o
	ec_dwmac_rockchip-objs := \\
		$(EC_STMMAC_OBJS) \\
		stmmac_platform-@KERNEL_STMMAC@-ethercat.o \\
		dwmac-rk-@KERNEL_STMMAC@-ethercat.o \\
		dwmac-rk-tool-@KERNEL_STMMAC@-ethercat.o
endif
endif"""
assert old in t, "anchor stmmac-pci block not found in Kbuild.in"
t = t.replace(old, new, 1)
p.write_text(t)
print("   Kbuild.in OK")

# ---- Makefile.am: dist 列表 ----
p = dev / "Makefile.am"
t = p.read_text()
anchor = "update.sh"
assert anchor in t, "Makefile.am anchor not found"
add = ""
for f in ["dwmac-rk-6.12-ethercat.c", "dwmac-rk-tool-6.12-ethercat.c",
          "dwmac-rk-tool-6.12-ethercat.h", "stmmac_platform-6.12-ethercat.c",
          "stmmac_platform-6.12-ethercat.h"]:
    add += "\t%s \\\n" % f
t = t.replace(anchor, anchor + " \\\n" + add.rstrip(" \\\n"), 1)
p.write_text(t)
print("   Makefile.am OK")
PYEOF

echo "== 4) configure.ac 增加 --enable-dwmac-rk =="
python3 - "$WORK" <<'PYEOF'
import sys, pathlib
p = pathlib.Path(sys.argv[1]) / "configure.ac"
t = p.read_text()
anchor = """AM_CONDITIONAL(ENABLE_DWMACINTEL, test "x$enabledwmacintel" = "x1")
AC_SUBST(ENABLE_DWMACINTEL, [$enabledwmacintel])
"""
new = anchor + """
AC_ARG_ENABLE([dwmac-rk],
    AS_HELP_STRING([--enable-dwmac-rk],
                   [Build the Rockchip dwmac-rk native driver [default=no]]),
    [
        case "${enableval}" in
            yes) enabledwmacrockchip=1
                 enablestmmac=1
                ;;
            no) enabledwmacrockchip=0
                ;;
            *) AC_MSG_ERROR([Invalid value for --enable-dwmac-rk])
                ;;
        esac
    ],
    [enabledwmacrockchip=0]
)
AM_CONDITIONAL(ENABLE_DWMACROCKCHIP, test "x$enabledwmacrockchip" = "x1")
AC_SUBST(ENABLE_DWMACROCKCHIP, [$enabledwmacrockchip])
"""
assert anchor in t, "configure.ac anchor not found"
t = t.replace(anchor, new, 1)
p.write_text(t)
print("   configure.ac OK")
PYEOF

echo "== 5) 自检 =="
fail=0
grep -q 'stmmac_ec_dvr_probe' "$DEV/dwmac-rk-6.12-ethercat.c" || { echo "FAIL: ec probe 未接线"; fail=1; }
grep -q 'rk_gmac-dwmac-ec' "$DEV/dwmac-rk-6.12-ethercat.c" || { echo "FAIL: 驱动名未改"; fail=1; }
grep -q 'dwmac_rk_create_loopback_sysfs' "$DEV/dwmac-rk-6.12-ethercat.c" || { echo "FAIL: tool 接线缺失"; fail=1; }
grep -q 'dwmac_rk_get_phy_interface' "$DEV/dwmac-rk-6.12-ethercat.c" || { echo "FAIL: tool 助手函数缺失"; fail=1; }
! grep -q 'rk_vendor_storage' "$DEV/dwmac-rk-tool-6.12-ethercat.c" || { echo "FAIL: BSP vendor 头未清"; fail=1; }
grep -q 'stmmac_ec_open_work' "$DEV/stmmac_main-6.12-ethercat.c" || { echo "FAIL: 延迟 open 未加"; fail=1; }
grep -q 'ENABLE_DWMACROCKCHIP' "$DEV/Kbuild.in" || { echo "FAIL: Kbuild 未加目标"; fail=1; }
grep -q '"stmmaceth"' "$DEV/stmmac_platform-6.12-ethercat.c" || { echo "FAIL: STMMAC_RESOURCE_NAME 未还原"; fail=1; }
! grep -rlq '#include "stmmac.h"' $(ls "$DEV"/*-6.12-ethercat.c "$DEV"/*-6.12-ethercat.h 2>/dev/null) || { echo "FAIL: 仍有裸 stmmac.h include"; fail=1; }
! find "$DEV" -name '*.rej' | grep -q . || { echo "FAIL: 存在 patch .rej"; fail=1; }
# 主线 6.12.114 基线对齐抽查：变换后的 ethercat 与 6.12.114 必须有差异（ecdev 变换存在）
for b in stmmac_main.c stmmac_mdio.c hwif.c; do
    [ -f "$ST612/$b" ] || continue
    if diff -q "$ST612/$b" "$DEV/${b%.c}-6.12-ethercat.c" >/dev/null; then
        echo "FAIL: $b 变换后与主线一致（变换丢失？）"; fail=1
    fi
done
[ "$fail" = 0 ] && echo "   全部自检通过"
exit "$fail"
