# Deep 休眠修复交接

## ✅ 2026-10-10：deep 休眠已修好，板上通过

`echo deep > /sys/power/mem_sleep` 后挂起 → RTC 闹钟 +20 s 唤醒 → 内核恢复（`PM: suspend exit`、
`resume rc=0`），调试版和正式版 SCP 各通过一次：

| 固件 | sha256 | 日志 |
|---|---|---|
| 正式版 `e902/fw-out/vendor-scp.bin`（= `pack-uboot/.../scp.fex`） | `b51ac23b…` | `verify-logs/deep-retest-20261010-012830/` |
| 调试版（当时的 patches-debug 0001–0009；0007 后来移到 archive，现在编出来是 `74cc39a2…`） | `4db24bc3…` | `verify-logs/deep-retest-20261010-012302/` |

### 最后一个根因：SCP 的 libdram 为 LPDDR5 算出的地址映射和 boot0 不同

10-01 的结论"DRAM 完好、卡在 BL31 warm boot"只对了一半。DRAM 内容确实保住了，但恢复后
**地址映射变了**：每个 64 字节块在所在的 64 KiB 窗口里换了位置。CPU0 从 BL31 入口
`0x48000228` 读到的是别处的代码（`17fffff5`，文件里是 `d2810600`），一直在跑、从不 WFI、
不打印，也不发 restore notify。之前用的加法校验和对"块换位置"不敏感，所以一直显示 `ok`。

一步步排除和证实（`verify-logs/deep-retest-20261009-*` / `20261010-*`）：

1. GIC 探针（debug 0005）：GICR0 仍掉电（WAKER 6、PWRR 0xD），GICD 在复位值——BL31 还没走到 GIC。
2. 让 SCP 把 DRAM 里的 BL31 导出来（archive/0007 + `tools/bl31-from-log.py`）：
   和 `monitor.fex` 比是 64 字节块的置换。
3. 位置敏感哈希（debug 0006）：挂起前 `4cb8819c`，恢复后 `5a3e8c38`，每次都一样。
4. 排除：SMC 交织（`0x0a000018`/`0x0a010018` 前后都是 0）、`mr1/mr2/tpr10` 换成 boot0
   训练后的值（哈希结果不变）。
5. CPU0 先跑 SRAM 里的探针（debug 0008，`tests/board/cpu0-resume-probe.S`）：A55 读到的
   BL31 和 SCP 看到的一样乱——不是 SCP 自己访问通路的假象。
6. 寄存器对比（debug 0009）：地址映射块 `0x0a130000` 有 4 个字不同

   |  | +0x0c | +0x10 | +0x14 | +0x18 |
   |---|---|---|---|---|
   | boot0 | 003f0909 | 00000101 | 1f020202 | 02020200 |
   | SCP 恢复后 | 003f0808 | 00000901 | 1f010101 | 01010100 |

7. 反汇编 libar100s.a 的 `mctl_com_set_controller_address_map`：这 4 个寄存器各有一处
   `dram_type == 9`（LPDDR5）专用分支，boot0 的 libdram 没有。按 para1 = 0xa0fa 手算，
   非 LPDDR5 分支的结果正好是 boot0 的值。这些寄存器控制器起来后就锁住了（事后写回无效）。

**修复**：`e902/tools/scp-addrmap-boot0.py`，由 `vendor-scp/build.sh` 在链接后自动执行：
把这 4 条 `bne <type>, 9` 改成无条件跳到非 LPDDR5 分支，改前逐字核对，不符就不动。
必须改链接后的镜像——`.a` 里这些分支带链接期重定位。改后 `0x0a130000` 恢复值和 boot0
一致，哈希 `4cb8819c -> 4cb8819c ok`，BL31 发出 restore notify，内核恢复。

### 顺带发现的坑

- **SCP 开机时不能读 BL31 所在的 `0x48000000`**（TrustZone 安全内存）。试过开机从 monitor 头
  读 boot0 的训练参数，结果之后挂起时 SCP 第一次读 DRAM 就卡死，只能断电。挂起流程里
  （SMC region 保存之后）读是没问题的。
- boot0 会把训练**后**的 DRAM 参数存进 monitor（BL31）头 `+0x30`：和它开始训练用的头部集合
  相比 mr1/mr2 = 0x80/0x88、tpr10 = 0x125f0000。实测不影响恢复，兜底表没有改。
- 调试固件很容易把 SCP 栈挤爆（栈顶 0x4002ec00，往下长到 .bss）：只剩 1636 字节时挂起流程
  会卡死。`build.sh` 现在会检查，剩余不足 2 KiB 直接报错。
- 挂起期间 FTDI 串口可能掉线重新枚举：`serial-cap.py` 会自动重连；救援用的 `RST` 发之前会
  重新设 57600。
- debug 0007 的 R_WDOG 守护没有生效（卡死后没有复位），已移到 `patches-debug/archive/`。

### 2026-10-10 晚：连续挂起会卡死 → WiFi 驱动的问题，已修，50/50 通过

`tests/board/deep-suspend-loop.sh`（N 次 RTC 唤醒的 deep 挂起，每次检查 rc、WiFi 网关、新 WARNING）
用正式版 SCP 跑，过了一部分就卡死在某次恢复里：`deep-loop-20261010-014548/` 第 13 次，
`-015845/`（LOGLEVEL=7）第 3 次。**不是 SCP/DRAM 的问题**，是 AIC8800 WiFi 驱动：

1. `wiphy_suspend` 断开连接，cfg80211 把 `disconnect_work` 排进队列；
2. 它跑起来时 `aicwf_sdio_suspend` 往往已经结束：`regulatory_hint_disconnect` →
   `rwnx_reg_notifier` → `rwnx_send_me_chan_config_req` 排进一条命令，但 bus tx 线程看到
   `is_bus_suspend` 已经停了 → 6 s 后 `cmd timed-out`（这个 kworker 绑在一个 CPU 上，
   "Disabling non-boot CPUs" 也被拖住 6 s）；
3. 超时路径直接 `aicwf_sdio_writeb` 写**已经挂起**的 SDIO 主机 → mmc 核心 retune →
   `smhc1 already disabled / already unprepared` 两个 WARNING，时钟引用计数被减成负数；
4. 当次或之后某次恢复卡在 `mmc2:390b` 的 `mmc_bus_resume`，A55 控制台此后无输出。

调用栈来自 `deep-retest-20261010-002239/arm.log`（`Workqueue: events disconnect_work`），
卡住的位置用 `pm_print_times` 找"calling 了但没 returned"的回调得到。

**修复**：内核补丁 `userpatches/kernel/sun60iw2-current/0031-aic8800-refuse-firmware-commands-during-system-suspend.patch`
——总线停下之前（等完 wake lock、摘掉 netdev 之后）开始拒绝新命令，再等 `ws_tx`
让已经通过检查的命令在总线还活着时跑完；被拒的 `ME_CHAN_CONFIG_REQ` 在 resume 里补发；
两个超时路径在总线挂起时不再碰 SDIO 主机。第一版是挂起一开始就拒，结果把断开时正常
能发出去的 6 条 `MM_KEY_DEL_REQ` 也拒了，改成现在这样。

**验证**：`deep-loop-20261010-204950/`，正式版 SCP（b51ac23b）+ 打了 0031 的 `aic8800_fdrv.ko`：
**50/50 通过**，rc 全 0，WiFi 每次都恢复（网关 2–7 s 后可达，中位数 3 s），没有新 WARNING，
没有 `cmd timed-out`；`cmd 0x1402 refused` 出现 ≥25 次（竞争仍在发生，但已无害）。
主机脚本在第 29 次时误报 STALL（那段时间 ssh 一直没赶上板子醒着的窗口，板子实际一直在跑），
板上日志 `board.log` 是事后取回的完整 50 次；`arm.log`（到 21:05:55）和 `arm-2.log`（21:06:44 起）之间有约 50 s 的串口空档（1–2 次循环）。
`deep-suspend-loop.sh` 现在把 A55 控制台有输出也算作还活着。

**注意：0031 还没进镜像。**板上（172.16.0.193）的 `aic8800_fdrv.ko` 是 10-10 在本机用
`toolchains/gcc-arm-11.2-2022.02`（和 build.sh 用的同一个）按 prepare-kernel.sh 的规则
（基线 2ac08e8c7 + 全部补丁 + a733 config）交叉编译后直接替换的（vermagic 一致，
md5 a71af91e…）；原模块备份在板上 `/var/lib/aic8800_fdrv.ko.orig-0929`。下次在构建机上跑
`tina-zero3w/build-image.sh`，内核 tarball 的 hash 会变，自动重编。

**2026-10-26 更新：0031 和 b51ac23b 都已进最终镜像，无需再手工替换模块。**
2026-10-26 在 Orin 构建的 Ubuntu 官方桌面最终镜像（`Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img`，
sha256 `30e89ed4…`）复用了 1.0.2 内核 deb（md5 `6037bd20…`，`aic8800_fdrv.ko` 含 0031 独有串
`cmd 0x%x refused: bus suspending`，vermagic `6.6.98-rt58-sun60iw2 SMP preempt_rt`），启动包里的
scp.fex 就是 b51ac23b（见仓库根 `ORIN-BUILD.md` 与交接根 `FINAL-DELIVERY.md`）。上面说的"待重编"
已完成；板上 172.16.0.193 那份手工替换的模块刷新镜像后自然被取代。剩余工作只有上板验收
（deep 挂起循环已验过 50/50；按键/USB/GPIO 唤醒尚未测过）。

### 2026-10-26/27：Ubuntu GNOME 最终镜像上板验收，deep 50/50 通过（附带发现 display 驱动 bug 链）

在 2026-10-26 Orin 构建的 Ubuntu noble+GNOME 最终镜像（`30e89ed4…`，scp.fex b51ac23b + 内核 deb
含 0031）上完整验收（`verify-logs/deep-loop-20261027-014541/`）：

- **deep 挂起循环 50/50 通过**：rc 全 0，WiFi 每次恢复（网关 1–2 s 后可达，min1/median1/max2），
  0 新 WARNING；s2idle 回归 rc=0。正式版 SCP + 0031 全部从镜像构建产物来（无手工替换）。
- **但有一个前置条件**：直接开机就跑会失败。这张 GNOME 镜像上，deep 挂起的 freeze 阶段会被
  **systemd-journald 拒冻**（`last_failed_step=freeze`，errno -16 EBUSY）——根因链是：
  DE0 显示引擎在无屏配置下疯狂产生 IOMMU 访问错误（`L1 PageTable Invalid`，地址 `0xfe000000`，
  开机几分钟几千条 WARNING），journald 被 journal 风暴打满（72% CPU、D 态），freeze 必败。
  plymouthd 也开机即卡死在同一显示驱动的 GEM 互斥锁上（D 态 `drm_gem_release`，kill 不掉）。
- **验收时的工作组合**（板上已固化，重启后仍需执行或做成服务）：
  1. 摘 plymouth（`plymouthd` 二进制改名 + `plymouth-{start,quit,quit-wait,read-write,log}.service`
     mask + initramfs hooks 删除后 `update-initramfs -u`）；
  2. `systemctl stop gdm3`（桌面会话占着 DRM 设备，是 freeze 失败的另一来源）；
  3. 显式 `echo deep > /sys/power/mem_sleep`（该镜像默认 s2idle，与 Tina 不同）；
  4. RTC 闹钟：`echo 0 > wakealarm; echo $(( $(date +%s) + 15 )) > wakealarm`，然后 `echo mem`。
- **发现但未修的内核 bug（挂账，需要内核补丁轮）**：
  1. DE0 无屏 IOMMU 风暴（源头，`sunxi-iommu-v2.c:405` + de0_iommu `Runtime PM usage count underflow`）；
  2. DE unbind（`echo 5000000.de > .../sunxi-display-engine/unbind`）后再 suspend 会在
     `fw_pm_notify → devres_for_each_res → rt_spin_lock` Oops panic（所以不要用 unbind 当止血手段）；
  3. plymouthd 开机 D 态卡死（等 GEM 互斥锁，疑似与 1 同根源）。
  非桌面镜像（Tina）没有 1/3 的受害面，所以 10-10 能直接 50/50。
- 验收后板上状态：plymouth 摘除、gdm3 已停（板子现在用串口/ssh，不开桌面）。

### 还可以做的

- 只测了 RTC 闹钟唤醒；按键、USB、GPIO 唤醒没测。
- 被拒后在 resume 里补发的 `ME_CHAN_CONFIG_REQ` 成功时没有打印，只能说没看到失败（失败会有 `cmd timed-out`）。
- 正式版这次没被 R-PIO（SPI 200）提前唤醒；如果以后出现，参考 debug 0003。
- 设备恢复总共约 2.2 s，可以看 `pm_print_times` 找慢的驱动。

---

# 以下是 2026-10-01 的交接（历史记录）

给下一个接手的 agent / 工程师。前置阅读：`tina-zero3w/docs/STATUS.md` 第六、七节。

## 现状一句话（10-01）

两个"未解决"问题在 10-01 03:02 那次测试（`verify-logs/deep-retest-20261001-030125/`）
里都查清了：**"假唤醒"不存在**（是 SCP 时间戳冻结造成的错觉，唤醒其实是 +20 s 的
RTC 闹钟），**内核不恢复的根因是 DRAM 类型错**——板子是 4 GiB **LPDDR5**，SCP 兜底
参数表却是通用 sys_config 的 **LPDDR4**（type 8），恢复后 DRAM 读出全零，CPU0 从
BL31 入口起来无代码可跑。兜底表已换成 boot0 自己用的 LPDDR5 参数集。
上板验证结果见文末「验证」一节。

## 已修复且板上验证 ✅

| 问题 | 修复 | 证据 |
|---|---|---|
| SCP 的 FDT 里 `/dram` 无参数（全零），闭源 dramlib 带零参数 save 即死 | `e902/vendor-scp/patches/0004`（全零时用内置表）；内核 `userpatches/.../0030` 补 dram_para00..31 + standby_param | 板上日志 `WRN:dram para all zero -- using built-in zero3w values` → `dram save done` → `dram up enter/done` → `cpu on` |
| dram_clk 用错（1200 vs boot0 实测 2400） | 表里改 2400 | 恢复日志 `DRAM CLK =2400 MHZ` |
| "进入后 ~0.13 s 假唤醒" | **不是 bug**：SCP 的 tick 来自 S_TIMER 的 SYS_CLK24M（mux 4，patches/0002），在 26 MHz DCXO 的板子上它由 PLL_REF 产生，而 `clk_suspend` 关掉了 PLL_REF——睡眠期间 tick 停走，`[xxxx.xx]` 时间戳完全不反映真实睡了多久 | debug 固件用 RTC 记时：`wake src 196 after 13 s real (rtc 68549 -> 68562), 0 ticks`（196 = RTC 闹钟；0 ticks = tick 冻结）。之前的"同秒去毛刺"放行了唤醒（跨了 RTC 秒）、"5 s 黑窗"按冻结的 tick 计时，把真正的 RTC 唤醒也忽略并屏蔽了→卡死在 wait_wakeup |
| **内核不恢复** | 兜底表（`patches/0004`）和 DTS（`0030`）改为 boot0 的 LPDDR5 参数集，见下 | 旧表恢复后 `dram sum bl31 899B65D3 -> 0 CHANGED, kernel 4FBDBA83 -> 0 CHANGED`，恢复横幅 `DRAM Type =8`；boot0 横幅是 `DRAM Type =9 (8:LPDDR4,9:LPDDR5)`、`DRAM_VCC set to 560 mv`、`vaild para:4  select dram para0` |

### DRAM 参数的来源（以后换板/换内存必须照此重取）

卡上 boot0 = `boot0_sdcard_orangepizero3w.fex`（md5 0ec43908…，与 pack-uboot 里同名文件一致）。
它有 4 组参数（"vaild para:4"）：头部 0x38 起 32 字 = para0，另有 `DRAM.ext` 表里三组
（0x374 起，2400/2040 MHz 变体）。boot0 选 para0；运行时打印的 para1=a0fa、tpr13=0x65
与头部完全一致，只有 para2 被自动扫描填入容量字段：头部 0x1001 → 运行时 0x10001001。
所以表 = boot0 头部 para0 逐字拷贝 + para2=0x10001001。取数方法：

```sh
dd if=<卡头备份 e902/backup/sd-head-*.img> bs=1024 skip=8 count=240 of=boot0.bin
python3 -c "import struct;print([hex(x) for x in struct.unpack_from('<32I',open('boot0.bin','rb').read(),0x38)])"
```

**不要再用** `u-boot/v2018.05-sun60iw2/sys_config.fex` 的 `[dram_para]`——那是通用 LPDDR4/1200 MHz 配置，
不是这块板子的内存。

## 工具改进（10-01）

- `e902/tests/board/deep-suspend-retest.sh` 重写：
  - 串口改用 `e902/tools/serial-cap.py`（每行带主机时间戳）；开始前清理残留读者、退出时一定收尾。
    **10-01 02:10 那次测试的日志是坏的**：01:03 那次测试的脚本卡在 ssh 上一直没退，它的两个
    `cat` 还占着串口，把 02:10 那次的数据分走了一半（`deep-retest-20261001-021022/` 与
    `-010337/` 里的日志互相交错，别再拿来分析）。
  - 挂起脚本 nohup 落盘在板上跑（`/var/tmp/deep-retest.log`），主机轮询，ssh 断开不丢结果；
  - 挂起前 `printk=8`、`console_suspend=N`、`pm_debug_messages`、`pm_print_times`
    （镜像是 `quiet loglevel=3` 启动的，之前所有 PM 打印都被吞了）；
  - 判定项：兜底表、dram save、真实睡眠秒数、DRAM 校验和、BL31 restore notify、内核恢复、
    是否被 RTC 闹钟唤醒（resume 时刻 vs 闹钟时刻）；
  - `SCP_FW=e902/fw-out/vendor-scp.bin` 可测正式版；
  - 恢复失败时自动在 SCP 控制台发 `RST` 重启板子（见下），不用再人工断电。
- `patches-debug/0004` 换成「RTC 记时唤醒报告 + DRAM 校验和 + 恢复心跳 + RST 救援」：
  - `wake src N after S s real (rtc a -> b), T ticks`（clk_resume 之后打印，波特率正常）；
  - save 前/恢复后对 BL31(0x48000000) 和内核代码(0x41000000) 各 64 KiB 求和：`dram sum ... ok/CHANGED`；
  - 启动 CPU0 前打开 A55 的 UART0（115200），BL31/内核早期恢复打印和崩溃信息能出来；
  - `wait ac327 resume` 期间每 5 个 RTC 秒打印心跳（PPU/RVBAR/CPU PLL/msgbox/UART0 LSR）；
  - 这期间在 SCP 控制台输入 `RST` → `pmu_reset()`（正常 reboot 走的同一路径）重启整板。
- `e902/vendor-scp/build.sh`：debug 补丁按逆序回退（新 0004 以 0002 为上下文，正序回退会失败留下脏树）。
- 旧的 RTC_GPR0「last wake record」方案作废：启动链会清 GPR0（每次都读到 0）。

## 固件

| 文件 | sha256 | 内容 |
|---|---|---|
| `e902/fw-out/vendor-scp.bin` | bd6c58e3… | 正式版，LPDDR5 兜底表 |
| `e902/fw-out/vendor-scp-debug.bin` | 9fe80d4c… | 同上 + 调试控制台(S_UART0 PL2/PL3 57600) + probes + 忽略 R-PIO(200) + 上述 0004 |

## 板子与工具现状

- 板子 `172.16.0.193`（DHCP 会变：主机没有 nmap，可用并行 `/dev/tcp/…/22` 扫 172.16.0.0/21），
  Tina 镜像 #65，ssh `ar0234-port/tools/ssh_board.sh`（orangepi/orangepi，sudo 密码同）。
- 串口：`/dev/serial/by-id/usb-FTDI_*`（E902，57600）和 `usb-1a86_*`（A55，115200），
  ttyUSB 编号会随主机重启互换，脚本按 by-id 找。
- RTC 记录：`sudo devmem 0x0709010C`（save_state_flag：0xf3f3XXXX=deep 流程，0x5001=wait_wakeup，
  0x7xxx=exit 步骤；断电清零）。
- 一键测试：`BOARD=<ip> bash e902/tests/board/deep-suspend-retest.sh`（烧 debug 固件+重启+挂起 20 s）。

## 验证（10-01 08:10，`verify-logs/deep-retest-20261001-081013/`，debug 923ec2a9）

| 步骤 | 结果 |
|---|---|
| 兜底表 | ✅ `dram para all zero -- using built-in zero3w values` |
| DRAM save | ✅ `dram save done` |
| 唤醒 | ✅ `wake src 196 after 19 s real`（RTC 闹钟，+20 s 准点） |
| DRAM 恢复 | ✅ `DRAM Type =9`，`dram sum bl31 899B65D3 -> 899B65D3 ok, kernel 4FBDBA83 -> 4FBDBA83 ok` |
| CPU0 上电 | ✅ PPU c0=0x108(ON)，RVBAR=0x48000228，CPU PLL 锁定 |
| BL31 → SCP restore notify | ❌ 没有；msgbox ARM→SCP 全程空，UART0 无输出 |
| RST 救援 | ✅ 发 `RST` 后 20 s 板子回来 |

**剩下的问题（唯一一个）**：DRAM 已完好，CPU0 也被拉起，但 BL31 的 warm boot
（0x48000228 → reset handler → MMU → psci_warmboot_entrypoint）没走到给 SCP 发
restore notify 那一步，也没有任何打印。注意 923ec2a9 那次 UART0 引脚没恢复
（PB9/PB10 function 2 由 boot0 设置、内核不管，VDD_SYS 复位后失效），所以"没打印"
还不能说明 BL31 没跑——**9fe80d4c 已补上引脚复用 + CPU0 运行/WFI 状态
（C0_CPU0_STATUS0 0x08860004：bit12 INSTRRUN、bit8 INSTRRET、bit4 WFI）**，
08:18 那次测试开始后主机两个 USB 串口都掉了（/dev/ttyUSB* 消失），没拿到数据。

下一步（板子断电重启、串口重新插好后）：
1. `BOARD=<ip> bash e902/tests/board/deep-suspend-retest.sh`（debug 9fe80d4c 已在 fw-out，会自动烧）；
2. 看心跳 `hb: c0 ctrl .. st ..`：
   - st 有 bit4（WFI）→ BL31 panic 了，ARM 串口（arm.log）应能看到 crash dump；
   - st 有 bit12/bit8 在变 → BL31 在跑但卡在轮询（看 arm.log 的打印定位）；
   - st 全 0 且 ctrl bit0=0 → 核没出复位，查 C0_RST_CTRL/CPU_SYS_RST；
3. 若 arm.log 能看到内核打印但卡在某个驱动 resume → `pm_print_times` 已开，最后一行就是凶手；
4. 通过后：`SCP_FW=e902/fw-out/vendor-scp.bin` 测正式版（无 R-PIO 过滤），再把
   `external/packages/pack-uboot/sun60iw2/bin/scp.fex` 同步为 vendor-scp.bin（bd6c58e3）。

当前卡上：debug 9fe80d4c（可用，不影响 s2idle）；板子停在 deep 恢复失败状态，需断电。
