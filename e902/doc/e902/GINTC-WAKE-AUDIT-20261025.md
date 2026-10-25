# GINTC 与唤醒源代码审计（2026-10-25，camera-e902 lane，离线）

> 本文档只记录**离线可得**的证据（反汇编/源码/构建验证）；GINTC 中断路由与
> PEK/USB 唤醒均**未上板**，不因本文宣称解决。台账对应 T38/T39 的后续。

## 1. GINTC：厂商链里没有可抄的使能序列（确认级，二进制证据）

对出货引导链做了全量引用扫描（字面量池 + AArch64 movz/movk 组合 + RISC-V lui
三种编码同时查 0x02055000 / 0x02056000）：

| 二进制 | 来源 | 结果 |
|---|---|---|
| boot0_sdcard_a733.fex | external/packages/pack-uboot/sun60iw2/bin/ | 零引用 |
| monitor.fex (bl31) | 同上，78609 B | 零引用 |
| u-boot（SD 头备份 20261011 提取，1.16 MB） | e902/backup/ | 零引用 |

bl31 确实配置**邻居块 0x02054000**（`plat/allwinner/sun60iw2p1/plat_pm.c`，
`bl31_platform_setup` @file 0x4228 与挂起路径 @0x8828 都调用 @0xc3b8 的配置函数）：
- `0xFFFFFFFF` → 0x02054004 + 0x10*n（n=0..12，13 个）
- `0xFFFFFFFF` → 0x02054104 + 0x10*n（n=0..7，8 个）
- `0xFFFFFBFF` → 0x020540E0（只清 bit10）
- 另有 CPUS 侧 0x07002004/14/24 ack、0x0701290|=7、0x02003f00=7、
  0x02002800=0x80000002、0x02002850=0x10001、0x03009008=0

但它**从不写 0x02055000/0x02056000** ⇒ 厂商固件从不把 GIC 中断路由给 E902。
T38 追记 9 的备选路线"反汇编 uboot/bl31 找 GINTC 写序列"**正式关闭**（结果为
不存在）。

## 2. GINTC：厂商 arisc 源码侧的线索（观察级）

- `ar100s/arch/riscv/plat-sun60iw2p1/inc/irq_table.h`：`irq_table[]` 是
  CPUS 中断 → GIC 号的**唤醒上报**映射（USB0/1 EHCI/OHCI、RTC ALM0、GPIOL/M
  S/NS、IRRX），GIC 号见 `irqnum_config.h`（如 GIC_R_ALARM0_IRQ=228、
  GIC_R_EXTERNAL_NMI_IRQ=220、GIC_R_IR_IRQ=238）。
- `grp_irq_table[]`（cpux irq → group irq，即 GINTC 组转发编程入口）在
  **所有平台（含 sun60iw2p1）都是空的** `{0,0}`；其消费者
  `group_irq_init/exit()`（service/standby/wakeup_source.c:65/79）因此是
  死路径。
- `intc_set_group_config()`（driver/intc/clic.c:179）给出厂商理解的组配置
  几何：`R_INTC_REG_BASE(0x07024000) + 0xC0 + (n/32)*4`，bit n%32，字节级
  RMW——这是 AR100 传统 R_INTC 布局（intc.c 的 group_config0..3 @ +0xC0），
  与手册 12.1.4 的 `RV_INTERRUPT_CTRL(0x02056000) INTC_CONFIG_REG0..7 @
  +0x10..0x2C` 是**两套不同寄存器**。0x07024000 在 A733 手册地址映射里属于
  什么、E902/CLIC 平台上是否真实存在，无源码/二进制证据，不盲写。

## 3. GINTC 实验固件 v7（本轮交付，未上板）

`e902-fw/src/gintc.c` 重写 + `fw.h`/`main.c`/`tests/host/mbox_test.c` 同步：
- 只用手册几何：`INTC_CONFIG_REG0..7 @ 0x02056000+0x10..0x2C`（每 GIC id 一位）、
  `SYS_INT_STATE0..6 @ +0x100`；监听 **CLIC 54–77 全部 24 条组线**（手册
  Table 12-2），废弃"CLIC input == GIC id"旧假设（来自作废的 RTC 区转储）。
- 按键：'M' 只读状态监视 / 'C' 纯监听基线 / 'G' 'H' 'L' 单 id 转发
  (GPADC70 / TIMER121 / LRADC69) / 'I' 计数 / 'g' 恢复。
- 安全：全部写操作=单位 RMW+原值保存恢复；编译期基址防呆断言；挂起轮询窗口
  保持 mailbox 服务（T29 不变量）。
- 构建验证：`make scpfw` 通过，`build/fw-scp-padded.bin` sha256
  `f96aa87acf20d657d28c76212aef7c0bd2acbfa9a47a609dc2a3636f4f1aae90`
  （2026-10-25 复审修正 C1–C3 后重链；修正前的 8276c861… 版本作废），
  槽位尺寸不变（105912 B）；`make hosttest` all passed
  （mailbox 协议测试 + 新增 mock 控制器测试 `tests/host/gintc_test.c`，
  UBSan+ASan 下跑真 gintc.c：全部 24 线武装/字节级恢复×3 轮、已使能线
  跳过、54+77 双端永久电平风暴下窗口完成且命中按 tick 限界、ISR 送达即
  掩蔽在投递时刻被观测、GINTC 配置单位 RMW+恢复、'M' 严格只读。
  该测试顺带抓出并修复一个真实 bug：唤醒位快照把掩码字截断进 u8 字段，
  57 号以上线的恢复值全变 0）；
  反汇编核验 gintc 代码仅访问 0x02056010..0x0205611C（保存/恢复序列完整），
  零 RTC(0x0709xxxx) 写；ISR 只在 54..77 界内掩蔽本线。
  复审修正内容：C1 移位下界化（bookkeeping 按 line-54 编 0..23）、
  C2 全量控制器恢复（INTIE/ATTR/CTL/IP + WAKEUP_MASK1 位 + 向量表项，
  新增 `clic_get_handler`）、C3 ISR 掩蔽 + 每 tick 限率重臂。
- **边界**：这是实验框架，不是"中断路由已解决"；闭环需要按
  `tests/board/GINTC-TEST.md` 上板（约 10 分钟）。**不要把生产镜像的
  vendor scp.fex 换成这版固件。**

## 4. 唤醒源代码审计（sun60iw2p1，观察级；真实唤醒需硬件实测）

| 源 | 源码路径 | 机制 | 状态 |
|---|---|---|---|
| PEK/PMU 事件 | driver/pmu/pmu-sun60iw2p1/pmu.c `nmi_int_enable()` | 挂起时置 `R_PRCM+0x324` bit1，PMU(AXP8191) 中断走 **NMI** 到 CPUS；`platform_nmi_handler` 上报 GIC 220 | 代码在位，未实测 |
| USB | service/standby/standby-sun60iw2p1/plat_standby.c `platform_standby_type()`/`usb_iso_suspend()` | 挂起入口若 E902 侧 `INTC_R_USB_IRQ(16)` 已使能 → 保留 USB 待机时钟/供电路径，否则全隔离断电 | 代码在位；是否使能取决于 Linux 侧挂起前的 wakeup 配置，未实测 |
| RTC 闹钟 | INTC_R_ALM0_IRQ(24) | 已有硬件实证（2026-10-10 deep 唤醒恢复通过） | ✅ 已验证 |
| GPIO 电源键 | driver/gpio_powerkey/ `gpio_pwrkey_wakeup_init()` | 解析 SCP FDT `standby_param/power-key-gpio` 配 PL/PM 下降沿中断 | **sun60iw2p1 不调用**（全树只有 sun55iw7p1 调用）；且 sun60iw2p1 的 standby_param 只解析电源轨/vdd-usb/osc24m-on |
| GINTC 组转发 | wakeup_source.c `group_irq_init()` | 见 §2，空表死路径 | 不适用 |

结论：A733 上按键唤醒走 PMU NMI（不是 gpio_powerkey），USB 唤醒条件是挂起前
E902 侧 USB 待机中断已使能。**两者都需要板边实测**（按键按一下 / 插拔 USB 看
能否唤醒 deep），源码侧无缺口可修。
