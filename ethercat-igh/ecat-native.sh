#!/bin/bash
# ecat-native.sh —— OPI5 原生 IgH EtherCAT 模式切换（唯一网口 fe1c0000.ethernet）。
#
# start 的清场式时序（每一步都兼容任意前置状态）：
#   1) 设备无论绑在 stock 还是 ec 驱动上，先双向 unbind
#   2) 强制重载模块——udev 冷插拔会把 ec 模块无参自动拉起（master_count=0
#      陷阱），必须显式 rmmod 后带 main_devices 重新加载
#   3) 【主线 6.12 特有】解除 PHY 硬复位：主线 mdio core 在设备移除时把
#      PHY reset 拉低保持，re-probe 前无人解除（fwnode_mdiobus_register_phy
#      先读 ID 后才可能 deassert）。必须在 modprobe ec_dwmac_rockchip 之前
#      做——平台驱动注册时会自动 probe 已 unbound 的 DT 设备，不是等到
#      手动 echo > bind 才 probe。
#   4) 绑定到 ec 驱动 → probe → offer → master 接管 → 延迟 open
#      （若 modprobe 时已自动绑定则跳过手动 bind，避免 I/O error）
#   5) GMAC 中断亲和挪离 RT 核（cpu4）
# stop 反序恢复。任何时候卡死都可以 reboot 兜底（内置驱动 =y 必恢复 eth0）。
#
# MAC 解析（2026-10-25 重构，保留 6.1 回退能力）：
#   - 6.1 BSP：ec 设备 MAC 恒为 serial 派生基址 00:00:a4:0a:65:eb
#     （stock rebind 会在一次开机内递增 eth0 地址，勿读 netdev 现值）。
#   - 主线 6.12：ec 设备 MAC = DT mac-address（u-boot env 注入），与
#     stock eth0 当前地址一致 → unbind 前读 /sys/class/net/eth0/address。
#   - 环境变量 EC_MAC 显式指定时优先，两种内核通用（格式校验，防注入）。
#   - 重入兜底：eth0 缺失（已处 EC 模式）时取已加载 ec_master 的
#     main_devices 参数，再退 /etc/ethercat.conf 缓存，仍无则 FATAL 并给步骤。
# /etc/ethercat.conf 的 MASTER0_DEVICE 每次 start 幂等同步为实际使用值。
set -u
ETH_DEV=fe1c0000.ethernet
STOCK_DRIVER=rk_gmac-dwmac
EC_DRIVER=rk_gmac-dwmac-ec
EC_MAC_DEFAULT=00:00:a4:0a:65:eb
# DT ethernet-phy@1 reset-gpios = gpio3 offset10 低有效（主线 6.12 需要）
PHY_GPIO_CHIP=3
PHY_GPIO_LINE=10
KVER="$(uname -r)"

msg(){ echo "[ecat-native] $*"; }
s(){ echo orangepi | sudo -S sh -c "$*"; }

# 版本判断：仅匹配真正的 6.1 版本族（6.1 / 6.1.x / 6.1-xxx）。
# 注意不能用 "6.1*" —— 该 glob 同样匹配 6.12.114！
is_61_kernel(){
	case "$KVER" in 6.1|6.1.*|6.1-*) return 0 ;; *) return 1 ;; esac
}

# MAC 必须是严格的 AA:BB:CC:DD:EE:FF —— 值会进入 sudo sh -c 的 root
# shell、sed 与 modprobe 参数，任何其他内容一律拒绝（防注入）。
valid_mac(){
	[[ "$1" =~ ^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$ ]]
}

resolve_mac(){
	if [ -n "${EC_MAC:-}" ]; then
		if ! valid_mac "$EC_MAC"; then
			msg "FATAL: EC_MAC 格式非法 '$EC_MAC'（需 AA:BB:CC:DD:EE:FF）"; exit 1
		fi
		msg "MAC: 显式覆写 $EC_MAC"
	elif is_61_kernel; then
		EC_MAC=$EC_MAC_DEFAULT
		msg "MAC: 6.1 serial 派生基址 $EC_MAC"
	else
		# 主线：优先读当前实际绑定的 eth0 地址（start 在 unbind 前调用）
		EC_MAC=$(cat /sys/class/net/eth0/address 2>/dev/null) || EC_MAC=""
		if [ -n "$EC_MAC" ]; then
			msg "MAC: 主线读实际绑定地址 $EC_MAC"
		else
			# eth0 不存在（如在 EC 模式下重入 start）：从已加载 master
			# 的实际模块参数解析，保证重入拿到与当前一致 的 MAC
			EC_MAC=$(cat /sys/module/ec_master/parameters/main_devices 2>/dev/null | cut -d, -f1)
			if valid_mac "$EC_MAC"; then
				msg "MAC: eth0 缺失，取自已加载 ec_master main_devices=$EC_MAC"
			else
				# 最后退到 /etc/ethercat.conf 上次 start 同步的缓存值
				EC_MAC=$(sed -n 's/^MASTER0_DEVICE="\{0,1\}\([0-9A-Fa-f:]\{1,\}\)"\{0,1\}$/\1/p' /etc/ethercat.conf | head -1)
				if valid_mac "$EC_MAC"; then
					msg "MAC: eth0 缺失，取自 /etc/ethercat.conf 缓存 $EC_MAC"
				else
					EC_MAC=""
				fi
			fi
		fi
		if ! valid_mac "$EC_MAC"; then
			msg "FATAL: 主线内核但无法解析 MAC（无 eth0、无已加载 master、conf 无有效值）"
			msg "       先执行 ecat-native stop 恢复 eth0，或 export EC_MAC=<AA:BB:CC:DD:EE:FF>"
			exit 1
		fi
	fi
}

phy_reset_release(){
	if is_61_kernel; then
		return 0
	fi
	s "gpioset $PHY_GPIO_CHIP $PHY_GPIO_LINE=1" \
		|| msg "WARN: gpioset 解除复位失败（PHY 可能无响应）"
	sleep 1
}

case "${1:-}" in
start)
    resolve_mac
    s "sed -i 's/^MASTER0_DEVICE=.*/MASTER0_DEVICE=\"$EC_MAC\"/' /etc/ethercat.conf"
    msg "清场：从两个驱动上解绑设备（若有）"
    s "echo $ETH_DEV > /sys/bus/platform/drivers/$EC_DRIVER/unbind 2>/dev/null"
    s "echo $ETH_DEV > /sys/bus/platform/drivers/$STOCK_DRIVER/unbind 2>/dev/null"
    msg "强制重载模块（先带 MAC 加载主站）"
    s "rmmod ec_dwmac_rockchip 2>/dev/null; rmmod ec_master 2>/dev/null"
    phy_reset_release
    s "modprobe ec_master main_devices=$EC_MAC" || exit 1
    s "modprobe ec_dwmac_rockchip" || exit 1
    if [ ! -d "/sys/bus/platform/drivers/$EC_DRIVER" ]; then
        msg "FATAL: ec 驱动未能注册"; exit 1
    fi
    if [ -e "/sys/bus/platform/drivers/$EC_DRIVER/$ETH_DEV" ]; then
        msg "设备已在驱动注册时自动绑定"
    else
        msg "手动绑定原生 EtherCAT 驱动（SSH 将断开）"
        s "echo $ETH_DEV > /sys/bus/platform/drivers/$EC_DRIVER/bind"
    fi
    sleep 3
    msg "中断亲和：GMAC 相关 IRQ 挪离 RT 核（cpu4）"
    s "for irq in \$(grep -E 'fe1c0000' /proc/interrupts | cut -d: -f1); do echo f > /proc/irq/\$irq/smp_affinity 2>/dev/null; done"
    sleep 2
    s "/usr/local/bin/ethercat master" | head -8
    msg "start 完成（'ecat-native.sh stop' 恢复）"
    ;;
stop)
    msg "解绑原生驱动"
    if [ -e "/sys/bus/platform/drivers/$EC_DRIVER/$ETH_DEV" ]; then
        s "echo $ETH_DEV > /sys/bus/platform/drivers/$EC_DRIVER/unbind"
    fi
    s "rmmod ec_dwmac_rockchip"
    s "rmmod ec_master"
    sleep 1
    phy_reset_release
    msg "恢复内置驱动"
    s "echo $ETH_DEV > /sys/bus/platform/drivers/$STOCK_DRIVER/bind"
    sleep 4
    s "ip -br link show eth0"
    msg "stop 完成"
    ;;
status)
    s "/usr/local/bin/ethercat master" 2>&1 | head -8
    s "lsmod | grep -E 'ec_master|ec_dwmac'"
    ;;
*)
    echo "usage: ecat-native start|stop|status"
    exit 1
    ;;
esac
