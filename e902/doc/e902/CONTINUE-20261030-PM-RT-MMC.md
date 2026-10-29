# Zero3W 底层问题续测：异步 PM 验收、RT 节流根因与缓解、MMC 死等待修复

2026-10-30（原始证据使用 UTC），由 zcode 执行并归档，Codex 续接独立复核。连接路径：Zero3W 调试串口 = 本机
Helios FT232H（`/dev/ttyUSB2`，115200；官方 FTBUS9J4=ttyUSB1 属 A7Z，CH340=ttyUSB0
属其他软件，两者未使用）。后续经 configfs 临时重建 gadget（ACM+NCM）恢复 USB 网口
SSH。Orin SSH = `zyi@192.168.55.1`（凭据不记录于仓库）。板子全程仅重启一次（安装 acl5 后），
未操作 A7Z/OrangePi5/其他介质。

板上证据目录：`/home/orangepi/e902-cont-20261030T1652Z/`；本地副本
`e902/verify-logs/continue-20261030T0000Z/`。

## 1. PM 验收（boot be23489e，acl4 内核 #9）

RECOVERY-20261029 遗留的默认异步 PM 分层与真 deep 全部补齐：

| 项 | 结果 | 证据 |
|---|---|---|
| pm_test=freezer，pm_async=1 | rc=0，5.02s | freezer-async.pre/post |
| pm_test=devices，pm_async=1 | rc=0，7.6s，GPU/WiFi/USB 全恢复 | devices-async.pre/post |
| pm_test=platform，pm_async=1 | rc=0，7.6s | platform-async.pre/post |
| s2idle 真挂起（RTC+20s） | PASS，22.7s 驻留，唤醒 IRQ67 | s2idle2.pre/post |
| deep 真挂起（RTC+20s，GNOME 全开） | PASS，23.3s，唤醒 IRQ67 | deep-real.pre/post |
| deep 连发 5 循环（RTC+15s） | 5/5 rc=0，全部 IRQ67 | deep-loop5.log |

每轮前后 ADC 读数保持 1796/163/1796/1309（GPADC PM 修复在真 deep 下有效），
无新内核 WARNING，无 aic8800 cmd timeout。**当前 GNOME 系统上 deep 不再需要
摘 plymouth/停 gdm3（P1 修复后 DE0 风暴未复现）。**

注：dmesg 时间戳为 monotonic，deep 期间冻结；判断 deep 驻留时长必须用
CLOCK_REALTIME 差值（date +%s%N），不能用 dmesg 时间差。

## 2. 满载 RT 节流：根因定位 + 缓解落地（已在板上持久化）

### 根因

NCM 双向满载（iperf3 并发双向，主机↔板 USB NCM）下：

- 采样 180×8 CPU 点：7 个 `rt_throttled` 点全部在 CPU0，CPU0 `rt_time` 峰值
  951.144ms（950ms/1000ms 预算被打满）；其余核峰值 ≤19ms。
- 全线程 CPU 时间对比（30s 负载窗口）：`irq/78-s-dwc3`（dwc3 gadget 中断的
  sunxi 副线程，SCHED_FIFO 50）烧掉 **24.4s 系统时间（79% 单核）**，
  `irq/78-dwc3` 0.87s；ksoftirqd/0 仅 30ms。RT 预算就是被它吃光的。
- 每次中断的线程开销约 1ms（厂商 dwc3/sunxi gadget 在 RT 线程内做重处理），
  满载时占空比必然超出单核 RT 预算 → 全系统 RT throttling（此前文档记录的
  `RT throttling activated` 与 NOHZ SCHED_SOFTIRQ 告警同源）。
- dwc3 gadget IRQ = Linux IRQ 78（wakeupgen 155），线程化是 RT 内核对未标
  IRQF_NO_THREAD 中断的默认行为，厂商 BSP 即如此。

### 缓解（已实施并验证）

把 IRQ 78 及其两个线程钉到 CPU6（`/proc/irq/78/smp_affinity=40` +
taskset）后，45s 双向满载重测：

- **全部 CPU 零节流点**；CPU0 rt_time 峰值 45ms（原 950ms）。
- CPU6 rt_time 峰值 858ms < 950ms 预算（该核为 USB 专用，仍留 10% 余量；
  若流量再翻倍可能触顶，节流将只影响 USB 核而非桌面）。
- dwc3 中断速率 avg 7684/s（原 797/s——NCM 聚合效率提升），全部落在 CPU6。

持久化（板上已 enable）：

- `/usr/local/sbin/zero3w-usb-irq-pin.sh`（10s 轮询守恒，处理 UDC 重绑/deep 恢复）
- `/etc/systemd/system/zero3w-usb-irq-pin.service`（multi-user 自启）
- 重启后实测：新内核上两线程自动钉在 CPU6（pid 13008/13009）。

**回退**：`sudo systemctl disable --now zero3w-usb-irq-pin && sudo bash -c 'echo ff > /proc/irq/78/smp_affinity'`

残余事项（正式内核级方案，待后续）：降低中断线程单次开销（把 NCM 包处理移出
FIFO 上下文）需要厂商驱动改造；当前缓解已满足桌面实时性目标。

## 3. sunxi_mmc 死等待修复（内核补丁 0044，acl5 已上板）

### 根因（源码级，Orin 树 bsp/drivers/mmc/sunxi-mmc.c）

`sunxi_mmc_wait_dma_done()` 在每次数据请求完成路径末尾轮询 IDMAC 描述符
OWN 位，但同一路径在它之前已经执行 IDMAC 软复位 + 关 DMA 使能 + FIFO 复位。
复位后硬件永远不会再清 OWN：正常完成时 OWN 已清（瞬时通过）；中止传输
（典型 = 系统挂起打断在途 SDIO 命令）时 OWN 永远为 1 → 必然空转
20000 次并打印 `wait dma hold bit clear timeout`。

### 复现（修复前，acl4）

WiFi iperf3 传输中触发 s2idle：每次恢复后 dmesg 3-4 条
`sunxi_mmc_host-4021000.sdmmc:[ERR]: wait dma hold bit clear timeout`
（= RECOVERY 文档中的 "SDIO DMA OWN 等待超时"，全文即此）。无在途传输时
挂起为 0 条——即该报文只在挂起点有 pending DMA 时出现。WiFi 均可自恢复。

### 修复与构建

- `userpatches/kernel/sun60iw2-current/0044-sunxi-mmc-remove-dead-idmac-own-wait.patch`：
  删除死等待调用 + 未用 helper + WAIT_CNT 宏，原位留注释。dry-run 回放
  通过（对 pre 备份文件）。
- Orin `zero3w-gpu-fix` 容器增量构建 Image（`make ARCH=arm64
  CROSS_COMPILE= LOCALVERSION=-sun60iw2 -j4 Image`，config SHA 与 acl4 相同
  `706361e6…`），`scripts/rc/make-kernel-ce-deb.sh` 重打包：
  `output/mmc-pm1/linux-image-current-sun60iw2_1.0.2+ce4.acl5_arm64.deb`，
  SHA256 `33ed51d37ff9a7fc95045cc60ea87ec3db88e6d3c92af248e0d063b5fbbbb790`。
  模块 payload 与 acl4 字节一致；GPADC 0043 补充模块（updates/，vermagic
  不变）继续有效，未重装。
- 板上 `dpkg -i` + 重启：运行内核 build #10（17:33:05 UTC 2026）。
  构建树备份 `output/mmc-pm1/pre/sunxi-mmc.c.orig`。

### 验证（acl5 内核 #10）

| 项 | 结果 |
|---|---|
| WiFi 传输中 s2idle 挂起/恢复 | **HOLDBIT_COUNT=0**（修复前 3-4） |
| deep 真挂起一轮 | rc=0，17.6s 实时驻留，IRQ67 |
| RT 双向满载 | 零节流点，dwc3 线程钉 CPU6（服务自启生效） |
| GPADC | 1796/163/1796/1309 |
| dpkg | linux-image 1.0.2+ce4.acl5 + a733-gpadc-pm-fix 1.0.0+acl4.1 均 ii |
| dmesg WARNING 计数 | 0 |

## 4. 蓝牙 LE 扫描（下列旧定性已被独立复核撤回）

现场：hci0 UP RUNNING（UART），经典 BT 正常；`hcitool lescan` →
`Set scan parameters failed: Input/output error`。

原始 HCI 层解码（bt-cmds.txt）：

1. `LE Set Scan Parameters`（完整 7 字节）→ status **0x0C Command Disallowed**。
2. `LE Set Scan Enable` → **无 Command Complete 事件**（仅 Number-of-Completed-
   Packets），BlueZ 等待超时即 EIO。
3. `Read Local Supported Commands` 64 字节按 spec 位映射解码：
   `LE Set Scan Parameters/Enable`、`LE Create Connection`、`LE Set Random
   Address` 均 **NOT-SUPPORTED**；`LE Read Buffer Size`、`LE Set Advertising
   Parameters/Enable` 均 SUPPORTED——与实测行为完全一致。

结论：aic8800 BT 固件（当前烧录版本）未实现 LE central/scanner 角色，
只保留了 advertiser + 基本 LE 信息命令。**不是内核/BlueZ bug**；修复需向
厂商/上游获取带 scanner 角色的 BT 固件或 patchram 并重新加载，属固件
供应链工作。经典 BT（L2CAP/RFCOMM）不受影响。

> **2026-10-30 独立复核更正（保留上文原始记录，结论已被实测推翻）**：
> 上文位图解码使用了错误映射（按 raw OCF 而非 spec/BlueZ 顺序命令编号；
> LE 块位于 Octet 25+）。用 btmon 5.72 对同一控制器 live 解码，LE Set
> Scan Parameters/Enable、LE Create Connection、LE Set Random Address、
> Extended Scan/Create Connection 位图**全部标记 SUPPORTED**；且
> acl6 #11 上实测：legacy LE scan 命令确被固件以 0x0C 拒绝（含“关闭”
> 方向，且 Command Complete 正常返回——上文“无 Command Complete”观察
> 不成立），但 **extended scan 路径完全可用**：`LE Set Extended Scan
> Enable` Success、收到 106 条 LE Advertising Report，`btmgmt find` 经
> 内核/BlueZ 栈成功发现多台设备（内核 use_ext_scan() 门控满足、无
> BROKEN_EXT_SCAN quirk）。`hcitool lescan` 只走 legacy 路径，其失败
> 不代表固件缺角色。**撤回**“固件未实现 central/scanner”“修复需固件
> 替换”结论；真实 central 连接建立仍未经 peer 实测。证据：
> `ce-followup/bt-review/`（btmon raw+解码日志、bounded 测试记录）。

## 5. 环境与杂项

- 主机侧 USB NCM 接口（enx860a…/enx1a80…）的 IPv6 link-local 会被
  NetworkManager 间歇性清空，重加 `ip -6 addr add fe80::…/64 dev <if>` 即可；
  已建 NM 配置 `zero3w-ncm`（autoconnect，link-local）。
- 板上 configfs gadget 为本会话临时重建（ACM+NCM，未持久化），重启后消失；
  `zero3w-usb-irq-pin` 服务持久。
- 10-29 的 lane 状态文件（state.json/task-state.json/progress.md）为旧工作流
  快照，本轮未更新（其 ubuntu-desktop-final 镜像流程已被 acl4/acl5 交付链
  取代）。

## 6. 遗留（下一轮候选）

1. RT 正式方案：dwc3 gadget 中断线程单次开销 ~1ms 的驱动级改造（Orin 树）。
2. 新整合整镜像（含 acl5 + pin 服务 + GPADC）的刷卡/整镜像启动验收仍未做。
3. 按键/USB/GPIO 唤醒、USB host 外设、连接器长期可靠性等未测项。
4. E902 GINTC 使能序列；原始失联根因（证据已灭失，无法归因）。
5. BT LE 扫描已于 acl6 实测通过，无需固件替换；真实 LE 连接仍待受控对端测试。
