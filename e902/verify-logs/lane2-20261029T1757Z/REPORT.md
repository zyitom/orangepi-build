# Zero3W 补测 lane2 报告（2026-10-29 UTC，实板 + 轻量软件验证）

主 Codex 授权的新 helper 会话；未触碰原 zcode 归档会话、A7Z lane、Orin 构建。
板子独占窗口内完成；全程无断电、无刷写、无 SCP/启动区/deep-PM 改动、无 0044 修改。

## 环境/身份（实测）

- 板：orangepizero3w，内核 `6.6.98-rt58-sun60iw2 #10`（acl5，
  `linux-image-current-sun60iw2 1.0.2+ce4.acl5`），boot-id
  `e864bd4a-9a6d-4b3a-a90e-2a15d30ad804`，包与 GPADC 补充包均 ii。
- 串口：Helios by-id `usb-SWJTU_Helios_FT232H_USB2Serial_Convert-if00-port0`
  = ttyUSB2 @115200（按 by-id 核对，未沿用旧脚本错误的 ttyUSB0/1500000）。
- SSH：USB NCM gadget 重建后 link-local
  `fe80::e88c:7eff:feb4:204e%enx1a80dd5836b3`。主机侧旧 NM 配置
  `zero3w-ncm` 绑定的是重建前的接口名，已 `nmcli con mod` 更新
  `connection.interface-name=enx1a80dd5836b3` 并激活（本机 NM 临时配置，
  可逆；密码均经 stdin/env，未入日志）。
- console=ttyS0（uart0）；UART2=2502000.uart→ttyS2 无持有者；SPI3=2543000.spi
  （sunxi-spi-ng）+ spidev3.0/3.1 无持有者；BT 在 ttyS1/USB，与本轮无关。

## 1) UART2 回环（11↔13，PB0/PB1=32/33）— PASS

`uart2-loop.sh`：3 波特率 × 确定性二进制（全字节覆盖）sha256 双端比对：

| 波特率 | 字节 | 结果 |
|---|---|---|
| 9600 | 512 | PASS |
| 115200 | 4096 | PASS |
| 1000000 | 16384 | PASS |

termios 以 `stty -g` 保存/恢复；uart-ng 绑定前后一致；无 unbind（无竞争者）。
acl5 内核 #10 上的短回归，对应原 6 项 detach/rebind 测试无需重跑。

## 2) GPIO 21↔23（PE1=129 SCLK / PE3=131 MISO）— 框架 PASS；21↔23 观测未连通

### 测试框架修正（按主 Codex 审查 5 点，全落实）

- `gpioevent_data` 16B 帧（`<QI4x`），短读累积解析；
- v1 事件 FIFO 仅 16 条：每个边沿 select(monotonic deadline) 后立即 drain；
- 关 FD 不回输入：输出 handle 一律 `GPIOHANDLE_SET_CONFIG_IOCTL` 显式转 input
  再 close；monitor 先申请 input、driver 后变 output，任一时刻仅一个输出；
  全部 fd 进 finally 清理；
- 参数校验（offset 范围/互异、pulses 1..32）；FAIL 时 `sys.exit(1)`；
- 纯软件预检 `gpio-abi-preflight.py` 全部 PASS（uapi 尺寸、ioctl 常量——
  含此前笔误的 `_IOR(0xB4,0x01,68)=0x8044B401`、16B 帧解析、FIFO 策略对比：
  先脉冲后批量 drain 在 16 深 FIFO 下丢 4 条，逐边沿消费零丢失）。
- 首次 bias 探针的方法论修正：只有输出 handle 持续持有时的读数才有效；
  本轮所有电平观测均在输出 handle 持有下进行，释放后浮空的读数不作数。

### 实测链

| 测试 | 结果 |
|---|---|
| PE1(129)→PE3(131)（21↔23）双向 | 电平恒 1（输出 handle 持有），10 脉冲无响应；bias 探针 pull-down→0 / pull-up→1 ⇒ 节点浮空 |
| 对照组 PB0(32)↔PB1(33)（经已知好线 11↔13，临时解绑 uart2 后恢复） | PASS 双向：0/1/0 跟随、10R+10F 严格交替、时间戳严格递增、高电平 ~50ms |
| 判别组 PE2(130)↔PE3(131)（pin19 MOSI ↔ pin21 MISO） | PASS 双向（同上质量） |
| spidev3 全双工 @1MHz（21↔23 视角） | RX 完全回显 TX(0xA5) ⇒ MISO 读到 MOSI，与 GPIO 判别组互证 |

**结论（观察级，非物理位置证明）：PE 库 GPIO 输出/输入/边沿/时间戳端到端
全部正常（PB 对照 + PE2↔PE3 双 PASS 证明）。软件观测与"pin19(MOSI/PE2)↔
pin21(MISO/PE3)"连通一致，且与"pin21↔pin23（PE3↔PE1）未连通"一致；这只是
电气连通性数据，不能等同照片/万用表的物理位置核对——实际杜邦线插在哪两个
针脚仍需人工实物确认，本轮不做任何改线要求。** uart2/SPI3 的 unbind 均由
外层 trap 保证 rebind，恢复后 pinmux/spidev/ttyS2 全部验证复原。

补充（重构后回归）：清理注册表重构 + 基线窗口修正后，PB 对照复跑 PASS
（`spi-speed/pb-regression-full.log`）。两相各记录到 1 个"窗口前事件"
（基线浮空→驱动低电平的转换被 armed 窗口捕获），已在工具中定义为测量窗
之外并计数上报（`pre_pulse_events`），窗内脉冲计数/交替/时间戳判定不变。

### SPI 速率下限（100kHz EINVAL）— 定性：符合声明范围的拒绝，非缺陷

| 项 | 证据 |
|---|---|
| 100kHz EINVAL 但 dmesg 零新增 | 驱动内所有失败路径都会打 sunxi_err（如 `sunxi_spi_set_clk` 的 "set clk freq %d not support"，spi-sunxi.c:651）；无日志 ⇒ EINVAL 在进驱动前产生 |
| 真实来源 | 主线性 core `__spi_validate`：`drivers/spi/spi.c:3992-3994`，`xfer->speed_hz < ctlr->min_speed_hz` 同步 `-EINVAL` |
| `ctlr->min_speed_hz` | `bsp/drivers/spi-ng/spi-sunxi.c:2710` = `SUNXI_SPI_MIN_FREQUENCY` = **187500**（`spi-sunxi.h:40`，注释 "SPI Controller support min freq 187.5Khz(24M/8/16)"） |
| 控制器范围 | min=187.5k（硬编码声明），max=DT `clock-frequency`=100MHz（DT 实测 BE 解码 100000000；probe 日志 `freq_100000000`；声明上限 `SUNXI_SPI_MAX_FREQUENCY`=150M） |
| 设备级 max | spidev3.0 DT `spi-max-frequency`=500000（仅影响 speed_hz=0 的默认速率；显式速率不受其限制，1MHz 实测可用） |
| 探针 ABI 排除 | 同一 transfer 结构/字段在 ≥187.5k 全部成功且 RX 回显 TX（word_delay/nbits 均合法；validate 对 nbits 自动补 single） |
| 有界速率矩阵（19↔21 回环） | 100000/187499 → EINVAL（预期）；**187500 边界精确可用**；200k–16MHz 16 档全部 OK 且 RX==TX（`spi-speed/matrix.log`） |

**结论：100kHz EINVAL 是 spi core 按 BSP 声明的控制器最小频率（187.5kHz，
对应 24M/8/16 分频下限）的合法拒绝，硬件分频约束 + 软件声明一致，不是
探针 ABI 错误也不是可修的源码缺陷 → 不打补丁。** 附注（仅记录）：BSP
`sunxi_spi_bus_setup`（spi-sunxi.c:920-923）本有对越界速率的钳位+警告逻辑，
但因 core 校验先行，低速率请求永远不会到达该路径；行为一致，无冲突。

### 本轮工具短检修正

- `pe13-gpio-loop.py`：phase 内全部 fd 进共享清理注册表（异常路径也保证
  SET_CONFIG→input + close）；事件帧读取加 EOF 守卫防 select/read 自旋；
  基线窗口 drain 并上报 `pre_pulse_events`。
- `spidev3-loop-probe.py`：fd 关闭进 finally；删除错误的未用 RD_MODE 定义；
  默认速率改 1MHz 并注明 187.5kHz 下限。
- `gpio-abi-preflight.py`：清理遗留表达式；重跑 PREFLIGHT PASS。

## 3) 正式 SCP 只读复核 — PASS

`vendor-scp-check.py --boot-device /dev/mmcblk1 --seconds 10`（boot
e864bd4a）：SCP SHA b51ac23b 匹配、加载文本与 boot payload 一致、
scp_tick 99.996 Hz（界内，每样本推进）、24MHz 共享计数器 24000008.8 Hz
（容差内）、sysfs 括号全过、DRDY 正确报告 NOT_DEPLOYED。仅证明已测的
ISR/timer，不冒充 DRDY/GINTC 实板通过。

## 4) 其余

- MMC 0044/DRDY 独立审计 helper 仍在运行（review 目录暂无 REPORT.md），
  本 lane 未改 0044、未部署内核、未启动任何重型构建。
- 未重复整轮 PM/RT/GPADC/BT 测试（原 agent 已完成且本轮无相关变更输入）。
- 板上遗留：无（/tmp 下测试脚本为临时代码，仓库内有权威副本；所有
  unbind 的设备均已验证恢复绑定）。

## 新增工具（本轮选择性提交）

- `e902/tests/board/pe13-gpio-loop.py` — cdev v1 GPIO 回环/边沿/时间戳测试
- `e902/tests/board/gpio-abi-preflight.py` — 纯软件 ABI/解析/FIFO 策略预检
- `e902/tests/board/spidev3-loop-probe.py` — SPI3 线序判别探针
- 本目录 `e902/verify-logs/lane2-20261029T1757Z/` — 全部原始日志
