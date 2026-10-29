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

## 2) GPIO 21↔23（PE1=129 SCLK / PE3=131 MISO）— 框架 PASS，物理 21↔23 开路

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

**结论：PE 库 GPIO 输出/输入/边沿/时间戳端到端全部正常（PB 对照 +
PE2↔PE3 双 PASS 证明）；实际外部连线为 19↔21（MOSI↔MISO，即旧文档接法），
用户所述 21↔23 之间当前为开路（浮空），21↔23 线不存在或未导通。**
不能按"用户确认过接线"强行 PASS 21↔23，也未认定为硬件/驱动故障——
需人工核对杜邦线实际位置（可能与旧文档 19↔21 一致）。uart2/SPI3 的
unbind 均由外层 trap 保证 rebind，恢复后 pinmux/spidev/ttyS2 全部验证复原。

### SPI 附注

BSP spi-ng 对 `speed_hz=100000` 的 SPI_IOC_MESSAGE 返回 EINVAL（速度下限），
1 MHz 正常；`RD_MAX_SPEED` 报 500 kHz（与 1M 实测可用并存，记录为事实）。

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
