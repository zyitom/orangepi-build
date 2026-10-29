# 上板测试脚本

## 当前正式 vendor SCP（2026-10-29）

先用只读检查，显式指定当前根分区所属的磁盘：

```bash
sudo python3 vendor-scp-check.py --boot-device /dev/mmcblk1 --seconds 10
```

它先校验 sunxi 启动包、SCP SHA256 和 Zero3W 安装身份；只有已审核的正式固件
`b51ac23b…` 才读取 SRAM。核对 44,760 字节运行代码后，从该二进制的真实 getter/ISR
指令定位 100 Hz 软件 tick，同时测共享 24 MHz 计数器和 sysfs 一致性。只以
`O_RDONLY` / `PROT_READ` 访问磁盘和 MMIO，不读 mailbox FIFO、不改引脚、不复位小核。
未知固件返回 INCOMPLETE（exit2），校验/测量失败返回 FAIL（exit1）。
共享计数器独立运行，单独通过不代表 E902 正在执行；软件 tick 才提供本次 ISR 运行证据。
扫描不到 DRDY ring 表示实验服务未部署，不是 PL4 硬件坏了。

当前板验、休眠准备测试失联事件、覆盖范围和恢复步骤见
[VALIDATION-20261029.md](../../doc/e902/VALIDATION-20261029.md)。
重新上电后的前三层串行准备测试和GPADC修复见
[恢复记录](../../doc/e902/RECOVERY-20261029-PM-GPADC.md)。当前缺少Helios恢复通道，
不继续processors/core、真正deep、DRAM调频或换SCP固件测试。

离线安全与测量回归：`python3 e902/tests/board/test_vendor_scp_check.py`，不算硬件验收。

## 历史实验脚本（不能直接用于正式固件）

下面三份脚本只适用于隔离实验固件。正式 SCP 的 ch3 归 BL31 独占，直接写入/读走
FIFO 会破坏电源管理 RPC，BL31 又没有超时。`rate.py` 的固定心跳地址也不属于正式固件，
其旧等待循环无上限。三份脚本现在默认在打开 `/dev/mem` **之前拒绝执行**。
只有现场已确认隔离实验固件、无 BL31 并发和具备断电恢复时，才可显式设置
`E902_LEGACY_UNSAFE_ACK=isolated-experimental-scp-no-bl31`；此开关本身不验证固件身份。

板上脚本（先推过去：`cat e902/tests/board/X.py | ar0234-port/tools/ssh_board.sh 'cat > ~/e902v2/X.py'`，
再 `sudo python3 ~/e902v2/X.py`）：

- `rate.py`      —— 以 CLOCK_MONOTONIC 为基准，测 S_TIMER1 计数速率、共享时间戳速率、E902 tick 频率
- `mbping.py`    —— 系统空闲时从 Linux 发 200 个同步 ping 到 E902，核对回包、统计往返时间
- `mbw.py <val>` —— 往 ARM→E902 通道 3 写一个 32 位字（用于测试组包超时对齐）

主机脚本：

- `uarttest-host.py` —— 在 TL101 上直接对 /dev/ttyUSB1 做回显与按键命令测试（先停 e902-console-recorder.py）

该串口命名同样是历史现场，不能按 tty 序号选择当前设备。当前 Zero3W 的 Helios
未枚举，FTBUS9J4 和 CH340 属于其他现场，禁止借用。

`e902-noble-check.sh` 会改 services/PAM/启动参数并重启，默认拒绝；历史复现需要
显式 `E902_APPLY_LEGACY_CARD_CHANGES=1`，不要当验收脚本运行。
`hw-sweep.sh` 会改全局 ftrace，默认拒绝；确需该旧诊断须显式
`E902_CHANGE_GLOBAL_FTRACE=1`。这些开关不是推荐的当前测试入口。

所有 /dev/mem 访问 FIFO 寄存器都用 `memoryview(...).cast('I')`，保证单次 32 位读写。
