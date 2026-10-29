# Zero3W E902 当前验收与待恢复现场（2026-10-29）

本轮由当前 Codex 直接执行，旧外部模型未调用。仅操作 Zero3W，不操作 A7Z 的卡/串口、
Orange Pi 5/RK3588。未刷引导区、未替换/复位 SCP、未写 mailbox、未改 PMU/DRAM 电压。

## 重新上电后的更新

用户重新上电后，板子已于新boot `97b2db1e…`恢复。单独的freezer/devices/platform串行准备检查
已通过，并发现、复现、修复了GPADC的runtime/system PM备份覆盖问题。修复补充包已安装。
原失联日志因RAM日志策略丢失，原挂起卡点仍未锁定；CPU下线/真正deep等高阶段尚未通过。
详情、回退与当前交付边界见 [恢复与GPADC修复](RECOVERY-20261029-PM-GPADC.md)。

## 先前阻塞记录：休眠准备测试后无法访问板子

Zero3W 在执行 Linux `pm_test` 分阶段测试后，172.16.0.193 的 ARP、SSH 失联；本机和
Orin 的已知地址访问均失败，既有蓝牙 SDP 连接也返回 No route to host。Helios 未枚举，
没有可用恢复控制台；未打开其他项目的 FTBUS9J4 或 CH340。不能区分整机卡住与链路故障。

测试为 transient unit `e902-pm-audit-20261029.service`，脚本
`/tmp/e902-pm-audit-20261029.py`；按 freezer → devices → platform → processors → core
顺序写 `pm_test`，每阶段写 `state=mem`，finally 恢复原 `[none]` / `[s2idle]`。
源代码 `kernel/power/suspend.c:suspend_enter()` 在 TEST_CORE 或更早阶段短路，不调用
`suspend_ops->enter()`；因此**没有计划进入真实 E902 deep standby**。
但失联后未取得阶段日志，不能证明最后完成哪一步、恢复逻辑是否执行，也不能归因 E902。
这轮 PM 测试为未通过/卡点待定位，不计通过，更不以旧 50/50 数据替代。

恢复后先取日志，不自动重放测试：

```bash
journalctl --list-boots
sudo journalctl -b -1 -u e902-pm-audit-20261029.service --no-pager
sudo journalctl -b -1 -k --no-pager
cat /sys/power/pm_test /sys/power/mem_sleep
cat /tmp/e902-pm-audit-20261029-result.json  # 仅本次系统仍在线时可能保留
```

若 previous boot 不是本次 e86870d1，应按 `--list-boots` 选对应 boot-ID，不盲用 `-1`。
先确认卡点、内核 WARN、最后挂起设备、WiFi 状态、桌面/相机状态，再决定软件修复。
当前需要 Zero3W 重新上电或恢复它自己的 Helios 通道；不借用另一块板的串口。
测试配置只写 sysfs，未写入启动配置或开机自启；重新上电不会自动重试此 unit。

## 本轮真实板测（失联之前）

身份：orangepi@172.16.0.193，包 1.0.2+ce4.acl4，内核 #9 PREEMPT_RT；
boot-ID `e86870d1-1a8a-4cf0-beca-0ca5668345d6`。
DT 仍沿用厂商 `model=sun60iw2` / `xunlong,orangepi-4-pro` 标签；检查器同时要求实际
`/etc/orangepi-release` 的 BOARD=orangepizero3w、SoC compatible 和根磁盘身份，不靠该标签猜板。

| 项目 | 实际结果及边界 |
|---|---|
| 启动包 | 对根磁盘 `/dev/mmcblk1` 只读解析；TOC checksum PASS；包 SHA256 `9c9beeb3f110dee91c03d94034ef1705b69395e74024a5ab29979dd84b512034` |
| SCP | 121104 B，正式 `b51ac23bf400613dada82b83210f2c06379953f9d3c85162a0ccf0e4e3cd9656`；不是 DRDY/debug/自研固件 |
| 实际运行代码 | E902 `0x40004128..0x4000efff` 共44760 B与启动包一致；SHA256 `ad8ed318e5a7472d3281c3c071ed7bee65505bc9568e817cd786e9b0f91607bc` |
| E902 定时 ISR | 从**实际 b51 二进制**反汇编 getter 0x4000546a / ISR 0x400053c2，二者均指向 time_ticks=0x4002c7c0（ARM phys0x6c7c0）；未套用不同 ELF 的 BSS 地址 |
| 空闲软件 tick | 10.000273s 增1000，99.99727Hz；21次采样均前进，PASS |
| 负载软件 tick | cpu4 + vm1/256MiB + verify，20.000206s 增2000，99.99897Hz；41次采样均前进，PASS；stress-ng五个 worker通过、失败0 |
| 共享计数器 | 空闲24.00000759MHz，负载24.00000739MHz；CLOCK_MONOTONIC_RAW双侧括号计时，PASS；它独立运行，不单独算 E902 执行证据 |
| Linux timestamp接口 | freqid=24000000；每次 sysfs counter/usec 均在对应 MMIO 前后读取值内，PASS |
| RTC实际闹钟中断 | 原无闹钟，独占 `/dev/rtc0` 后 +5s，5.79844s 收到事件0x1a0（含 RTC_AF）；自己的闹钟已清理，PASS；这是清醒态 IRQ，不是 E902 deep 唤醒 |
| DRDY ring | 按 magic/version/self-address/size 在 SRAM A2只读扫描无 ring，NOT_DEPLOYED；不算外部中断测试失败 |
| remoteproc/rpmsg | 空设备目录符合厂商 SCP 架构，不据此判驱动缺失；没有固件侧 rpmsg 服务 |
| Linux PM准备 | 本轮执行后失联，未取得阶段结果，NOT PASSED / 待恢复取证 |

原始文件位于接管目录 `e902-direct-20261029T0519Z/`：01空闲、02RTC、03负载、
04失联事件、05蓝牙访问尝试、06Orin模拟测试；反汇编和 pm-audit 源码亦保存。

## Orin 上的软件测试（不能算板测）

Orin AGX / 现有 `zero3w-gpu-fix` arm64 `orangepi:latest` 容器，GCC11.4、`make -j4 hosttest`，
隔离目录 `/tmp/e902-host-audit-20261029T0529Z`；不改 `/root/orangepi` 构建快照。

- 真正 `src/msgbox.c` / `src/main.c` 对 mock FIFO：`mbox host test: all passed`。
- 真正 `src/gintc.c` 对 mock CLIC/GINTC，ASan+UBSan：`all controller checks passed`。
- 这两项验证**自研实验固件的软件逻辑**，不能证明正式 b51 已提供 app mailbox/GINTC 服务。
- 本轮新增只读检查器离线10组回归通过，覆盖坏校验、超界包头、未知固件拒绝、tick回绕、
  停滞/错误频率、5个旧脚本默认拒绝、正式构建清单排除实验补丁及`--clean`拒绝。
- 正式SCP构建脚本固定0001–0004，发现缓存中已有DRDY实验则拒绝，编译最多4 jobs。
  构建器只做清单/保护分支与语法验证；未重编固件，不能把这些测试当作新SCP构建通过。

## 功能覆盖与剩余条件

| 功能 | 当前结论 | 继续所需条件 |
|---|---|---|
| SCP启动、定时器中断、软件tick | 本轮已证实 | 恢复板后复核无状态变化 |
| shared timestamp跨域/内核接口 | 本轮已测 | 相机事件时序不是本轮E902 ISR测试的替代物 |
| deep/DRAM自刷新恢复 | 历史b51旧内核50/50；当前acl4未通过PM准备测试 | 先定位本次挂起卡点，准备恢复控制台，再RTC自动唤醒逐项验证 |
| DRAM调频 | 当前真实存在a020000.dmcfreq，2400MHz，4档；本次启动transition=0，仅枚举不算PASS | 先恢复；审查Linux→SMC→SCP路径和恢复条件。驱动使用ccu-ddr.c，不能误用ccu-ddr-v2的硬件DFS实现说明 |
| Linux→BL31→SCP电源RPC | 不能用直接ch3 ping来测试；普通系统运行不是全协议验证 | 受控休眠/恢复等正式接口测试；禁止任意SIP startup重入 |
| DRDY PL4/PL5外部IRQ和延迟 | 实验0005及915cdc63固件有缓存，未部署；不算完成 | 审核固件/引脚所有权/安全栈空间；明确固件部署和恢复安排，外部边沿/相应模组 |
| GINTC跨域IRQ路由 | 仅软件mock通过；厂商固件无通用转发服务 | 隔离实验固件及物理恢复条件；用0x02056000，不写RTC0x07090000 |
| S_UART/S_SPI/S_TWI/S_PWM/IR/DMA | CPUS外设能力不等于正式SCP提供了可调用服务；本轮未实测这些服务 | 对应固件服务、核间/引脚所有权、附件和回环。Linux UART2/SPI3已有板测不能代替E902驱动测试 |
| 按键/USB/GPIO/IR唤醒、poweroff再上电 | 未完成 | 板旁操作、相应输入及恢复通道；不无人值守关机 |
| 长时间低功耗/RTC掉电保持/功耗 | 未完成 | 供电保持/断电及电流测量设备 |

TRNG、LRADC、GPADC属于CPUS域外设，但可以由Linux驱动，并不自动等于E902程序驱动它们。
此前Linux相关证据保留；本轮失联后未重测，不重复计分。所有未执行项均不写为通过。
