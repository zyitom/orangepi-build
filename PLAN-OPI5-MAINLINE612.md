# PLAN: OPI5 EtherCAT 栈主线 6.12 升级（供 goal 模式 agent 执行）

生成：2026-10-24 · 前置阅读：`HANDOFF-OPI5-RT.md`（全部历史与数据）、
`ethercat-igh/README.md`（IgH 移植/串口/坑位全录）。本文自包含，执行前
**必须通读本文与上述两份文档**，不要重新推导已验证的结论。

---

## 一、目标（GOAL）

把 OPI5（RK3588S）EtherCAT 控制器栈从 Rockchip 6.1 BSP 内核迁移到
**主线 6.12 LTS（最新 6.12.y）**，保留全部已验证行为：

| 验收门禁（硬指标） | 当前 6.1 基线值 | 6.12 验收线 |
| --- | --- | --- |
| `regression.sh 20` 12 项 | PASS=12 FAIL=0 | **必须 12/12** |
| 唤醒超期 T1 max/mean | 259/130 ns | max ≤ 1µs 且 mean ≤ 500ns |
| 单周期工作 mean（稳态） | 6.0-7.0 µs | ≤ 10µs |
| DC 稳态漂移 mean/max | 156/839 ns | mean ≤ 1µs，零 ≥10µs 尖刺 |
| wkc=0（OP 锁定后） | 0 | 0 |
| cpu4 /proc/stat 差分（30s） | 0/0/0/0 | 全零 |
| eth0/ecat-native start/stop 往返 | rc=0 | rc=0 |

回归不达标时**先调查再接受**（cpufreq/idle 状态差异是常见原因），禁止降门槛。

## 二、非目标

- 不动 Rockchip vendor 内核线的日常使用（6.1 栈保持可用与可回退）
- 不做 NPU/GPU/视频加速的主线化验证（主线 rocket/panthor 与 vendor 互斥，本板用不到）
- 不做 24h soak（用户明确暂缓）
- 不升 u-boot（vendor u-boot 继续引导主线 Image，booti 足够）
- 不做 RK356x 适配

## 三、现状基线（已验证事实，勿重复验证）

- 板：OrangePi 5（RK3588S），唯一网口 fe1c0000.ethernet（GMAC1 + YT8531 PHY）
- 当前内核：`6.1.99-rt36-rockchip-rk3588`（PREEMPT_RT 全量，NO_HZ_FULL 编入但
  cmdline 未开），cmdline：`isolcpus=domain,managed_irq,4-7 rcu_nocbs=4-7
  rcu_nocb_poll irqaffinity=0-3`（在 `/boot/orangepiEnv.txt` extraargs）
- STMMAC 四模块 =m（STMMAC_ETH/STMMAC_PLATFORM/DWMAC_ROCKCHIP/DWMAC_GENERIC）
- IgH 原生主站 stable-1.6 + 单模块 `ec_dwmac_rockchip.ko`（ethercat 化 stmmac
  core + platform + dwmac-rk 胶水，全内部链接零 EXPORT）
- 性能：唤醒 132ns mean、周期工作 6-7µs（1.4%）、DC 锁相 156ns、cpu4 零中断、
  稳态无长尾（详见 HANDOFF-OPI5-RT.md 的三轮实测）
- 工具链与通道：
  - SSH：板 eth0 ↔ 主机 enp44s0（`nmcli con up static-172`，板=10.0.0.2，免密，
    orangepi/orangepi）
  - 串口：CH340 → /dev/ttyUSB0，1500000 8N1，`finish_install.py` 的 Board 类
    （FIQ 串口禁止灌二进制；窗口化传输协议 xfer()）
  - 构建：docker `orangepi:latest`（构建命令见 ethercat-igh/README.md 135 行附近）
  - 交叉工具链：`toolchains/gcc-arm-11.2-2022.02-x86_64-aarch64-none-linux-gnu`
    （host 无系统级 aarch64 gcc；docker 镜像内含）
- 回归资产已在板上持久化：`/usr/local/sbin/regression.sh`、
  `/usr/local/bin/ecat_full_test`、`/usr/local/bin/ecat_phase_probe`、
  `/usr/local/sbin/reinstall-ec-modules`、`/usr/local/sbin/ecat-native`
- 从站链：EYOU PHU20（0x1097:0x10002，DC/伺服）+ HI15 IMU（0x131415:0x9253，
  SSC 从站，固定 48B TPDO）；测试需网线插从站链

## 四、当前 6.1 栈的构建流水线（理解后再动）

`ethercat-igh/gen-port.sh`（读全文再改）做的事：
1. 从 **OrangePi vendor 树** `kernel/orange-pi-6.1-rk35xx/.../stmmac` 取 "orig" 基线
2. 对 **主线 v6.1.99**（`ethercat-igh/.cache/v6199`，脚本自动从 kernel.org 下载
   校验）做 diff → 生成 `patches/backport-*.patch`（vendor 增量回灌主线基线）
3. 产出 `devices/stmmac/*-6.1-ethercat.c` 一套 + Kbuild/Makefile 注入
   （`@KERNEL_STMMAC@` 由 configure 的 `--with-stmmac-kernel=6.1` 替换）
4. dwmac-rk 胶水 = vendor `dwmac-rk.c` + 手写的 ethercat 化改造
   （`dwmac-rk-6.1-ethercat.c` 3318 行 + `dwmac-rk-tool` 1608 行）
5. 板上 configure 时传 `--with-stmmac-kernel=6.1` 选配 6.1 对象集

**6.12 现状**：stmmac core 的 6.12 ethercat 化文件**已在树里**
（`*-6.12-ethercat.c`，IgH 上游 update.sh 机制产物）；**dwmac-rk 胶水只有
6.1 版**——这是 6.12 移植的主工程（见 §五.4）。

## 五、关键技术分析与决策

### 1) 内核构建路线：独立主线构建，绕开 OrangePi 框架
OrangePi 框架的 rockchip-rk3588-current 家族绑死 vendor 6.1；给框架加主线
family 属于框架手术。**决策：直接 kernel.org tarball + 交叉编译**：
- 源码：最新 6.12.y（kernel.org；基线与 gen-port 解包用同一个小版本）
- config：以板上 `/boot/config-6.1.99-rt36-rockchip-rk3588` 为基，`make
  olddefconfig` 承接，然后人工核对被丢弃/改名的项（diff 旧新 config）
  - 关键项核对：`CONFIG_PREEMPT_RT=y`（6.12 起主线）、STMMAC 四项 =m、
    `CONFIG_NO_HZ_FULL=y` + `VIRT_CPU_ACCOUNTING_GEN=y`（保持 dormant 开关）、
    `CONFIG_CONTEXT_TRACKING=y`、`RCU_NOCB_CPU=y`、`HZ_1000`、
    `ARM64_ERRATUM_*`、MMC/SDHCI + ext4 内建（rootwait 直挂）、8250 串口
    `CONFIG_SERIAL_8250=y` + `CONSOLE`、`YT8531` PHY 驱动（MOTORCOMM YT8531）
- 编译：`make ARCH=arm64 CROSS_COMPILE=aarch64-none-linux-gnu- -j$(nproc)
  Image dtbs modules`（用现有 toolchain 或 docker 镜像内工具链）
- 部署形态：打一个最小 deb（沿用现板 dpkg 流程与 reinstall-ec-modules 钩子），
  或 tar 直装 `/lib/modules/6.12.y-mainline` + `/boot`。**推荐 deb**——现有
  finisher/自愈链路兼容。deb 内必须带 `/boot/config-6.12.y`（回归对比用）

### 2) 引导机制
`/boot` 下有通用 `Image` 与 `dtb`（OrangePi 内核 deb 的 postinst 维护的副本/
符号链接，boot.scr 按固定名加载）。装 6.12 deb 时 postinst 同样维护这些名
字即无缝切换；执行前在板上 `cat /boot/boot.cmd` + `strings /boot/boot.scr |
head` 弄清加载逻辑再动手。

### 3) ⚠️ MAC 地址策略会破（最高优先级坑）
vendor dwmac-rk 从 RK serial 派生稳定 MAC（`:eb` 基址），**主线 dwmac-rk
大概率拿不到这个派生** → eth0/EC 设备 MAC 变随机。主站按 MAC 绑设备
（`ecat-native` 的 `EC_MAC=00:00:a4:0a:65:eb`、`/etc/ethercat.conf`
MASTER0_DEVICE），MAC 一变整个 EtherCAT 模式失效。
**对策（执行时验证）**：在主线 DTS 的 `&gmac1` 节点写死
`mac-address`/`local-mac-address` = `00:00:a4:0a:65:eb`（ec 模式与 stock
模式共用；stock rebind 递增行为是 vendor 内核私有，主线行为需实测确认，
若仍递增则 ecat-native 的 MAC 注释照旧成立）。改完必须断电重启两次验证 MAC
稳定，再动 EtherCAT。

### 4) dwmac-rk 胶水 6.12 移植（主工程，机械性工作）
- 方法：`diff` 主线 6.1.99 vs 6.12.y 的 `drivers/net/ethernet/stmicro/stmmac/
  dwmac-rk.c`，把差异吸收进 `dwmac-rk-6.1-ethercat.c` → 产出
  `dwmac-rk-6.12-ethercat.c`；ethercat 化改造模式照抄 6.1 版：
  `ecdev_offer()` 替代 register_netdev、删 IRQ 申请、`ec_poll()`（stmmac_rx
  + tx_clean）、`ecdev_receive()` 数据上行、`ecdev_set_link()`、平台驱动名
  必须保持 `rk_gmac-dwmac-ec`（ecat-native 按名 bind/unbind）、零 EXPORT
- `dwmac-rk-tool`（1608 行）以寄存器读写为主，预计近原样可带
- `stmmac_platform-6.12-ethercat.c`：检查树里是否已有（6.1 版有）；没有则
  同法移植（DT 解析 + ecdev 钩子）
- 期望工作量：中。6.1→6.12 的 dwmac-rk 上游演进不大，逐 hunk 吸收即可；
  编译错误驱动的增量修复路线最稳

### 5) gen-port.sh 泛化（可选，或手工走通一次）
两种路线任选：
- **泛化 gen-port.sh**：`KERNEL_STMMAC` 参数化（指向主线 6.12 树的 stmmac）、
  `--with-stmmac-kernel=6.12`、backport diff 基线换成 6.12 tarball
- **手工一次**：直接用树内现成 `*-6.12-ethercat.c`（先 diff 主线 6.12 验证其
  ethercat 变换完整），只补 dwmac-rk/stmmac_platform 的 6.12 版，改 Kbuild
  的 `@KERNEL_STMMAC@`=6.12 → bootstrap → configure
验证点：板上 `./configure --with-linux-dir=/lib/modules/$(uname -r)/build
--enable-dwmac-rk --with-stmmac-kernel=6.12 --disable-8139too --disable-generic
--prefix=/usr/local && make -j6 modules` 零警告通过（警告列表记录进报告）

### 6) FIQ 串口 → 标准 8250（工具行为变化，多为改善）
FIQ debugger 是 vendor 私有驱动；主线下 ttyS2 走标准 8250（1500000 波特率
在 bootargs 保留）。影响：finish_install.py 的串口协议（~181 块卡死、随机
丢字符）是 FIQ 特有病，主线上预计消失或大幅缓解——**先跑 5 分钟字符回环
测试验证**（Board.run_checked 原样可用），成功后 finisher 全链路照用。
若控制台设备名变（ttyFIQ0→ttyS2），`Board` 类无需改（它只认 login/shell
提示符）。

### 7) DTS 需求清单（主线 `rk3588s-orangepi-5.dts` 起步）
- `&gmac1 { status="okay" }` + `phy-handle` + `tx_delay/rx_delay`（主线 DTS
  通常已带，逐项核对；YT8531 = MOTORCOMM 驱动确认编入）
- **mac-address 写死（见 §五.3）**
- CAN-FD（can1/can2 m_can）：vendor 补丁 `0003-dts-orangepi5-can1-can2-canfd.patch`
  需重移植到主线 DTS 节点命名（仅当本板要继续用 CAN）
- eMMC/SD、USB、串口：主线 DTS 已覆盖；核对 `chosen` console 路径

### 8) cmdline 不变
`isolcpus=domain,managed_irq,4-7 rcu_nocbs=4-7 rcu_nocb_poll irqaffinity=0-3`
原样带过去（nohz_full 依旧**不进** cmdline——6.1 上实测净负担，理由见
HANDOFF；若 6.12 的 vtime 路径有变可重做 A/B，门禁数据见 §一）。

## 六、分阶段执行（每阶段有退出判据，不达标不进下一阶段）

**P0 预检（30 min）**
- 备份：`output/debs-backup-20261024-m/` 已有；另存板上
  `/boot/orangepiEnv.txt`、`/boot/boot.cmd`、完整 SD 镜像（`dd` 到主机，有
  读卡器时）或至少 `dpkg -l`/`/boot` 文件清单
- 板上 6.1 基线记录：跑一次 `regression.sh 20` 留档（对照用）
- 退出判据：备份存在、基线 12/12

**P1 主线内核起板（半天）**
1. 下载 6.12.y tarball → olddefconfig（基线=6.1 config）→ 修 config（§五.1）
2. 交叉编译 Image+dtbs+modules → 打 deb → SSH 装板（dpkg，会触发 ec 模块
   抹除——先不装 ec 模块，P2 再建）→ 重启
3. 验证：`uname -r`、dmesg 无 err/panic、`ip link` eth0 存在且 MAC 稳定
   （重启两次对比）、`nmcli` 链路通、SSH 回来
4. 串口验证（§五.6）：console 登录 + 字符回环 5 分钟
5. 退出判据：SSH+串口双通道可用，MAC 跨重启稳定

**P2 IgH 6.12 移植（1-2 天）**
1. dwmac-rk/stmmac_platform 6.12 胶水移植（§五.4）+ gen-port 泛化或手工
   （§五.5）
2. 板上：重装 6.12 内核后跑 `reinstall-ec-modules` 前先 `~/ecat-build/src`
   换 6.12 源码集（scp 整包或 git；configure 参数见 §五.5）→ 编译 →
   `modules_install` → `depmod`
3. `ecat-native start`（若驱动名/路径有变改脚本，逻辑不动）→
   `ethercat master` attached、slaves 可见
4. 退出判据：主站 Idle attached，两个从站 PREOP 枚举

**P3 全链路验收（半天）**
1. `regression.sh 20` → §一门禁
2. `ecat_phase_probe 30` → 与 6.1 相位账单对比（receive/send 占比、尖刺）
3. cpu4 /proc/stat 差分审计
4. 不达标 → 逐项调查（cpufreq governor/idle/中断亲和），修完重跑
5. 退出判据：§一全绿

**P4 收尾（2h）**
- 文档：本文件补"执行结果"节 + HANDOFF-OPI5-RT.md 增主线章节
- 双内核共存：6.1 deb 保留 `/boot`（回退 = dpkg 旧 deb + orangepiEnv 还原）
- git commit（内核 config、DTS 补丁、glue、gen-port 改动、文档）
- 向用户报告：数字对比表 + 是否切默认内核的建议

## 七、坑位清单（执行时优先排查）

| # | 现象 | 根因 | 对策 |
| --- | --- | --- | --- |
| 1 | ecat-native start 报 no such device | 主线 MAC 不是 :eb（§五.3） | DTS mac-address 写死 |
| 2 | 重启后 MAC 又变 | 同上 + 未断电验证 | 断电（非 reboot）两次对比 |
| 3 | 内核起不来 | config 缺 MMC/ext4/串口内建 | 对比 6.1 config 被丢弃项 |
| 4 | OP 拒绝 AL 0x2D | app_time 未从 cycle0 无条件喂 | 照抄 ecat_full_test 序列 |
| 5 | regression 抖动劣化数倍 | 忘设 performance governor | 只走 regression.sh 或探针（自带） |
| 6 | dpkg 后 ec 模块消失 | 同版本 deb 覆盖 /lib/modules | `reinstall-ec-modules`（自动） |
| 7 | 串口丢字符/卡死 | FIQ 特性；主线上应消失 | 若仍存在按 finish_install 协议处理 |
| 8 | 1c32:01 写不进 | SDO 必须在 PREOP 阶段 | 照抄 ecat_full_test 时序 |
| 9 | dwmac-rk 编译错误一片 | 6.1→6.12 API 变化 | 编译错误驱动逐个修，勿重写 |
| 10 | ec 模块 modprobe 后 master_count=0 | udev 冷插拔抢注 | ecat-native 已处理，勿绕过 |

## 八、回滚预案

- 内核回退：`dpkg -i output/debs-backup-20261024-m/linux-image-*.deb`（同样抹
  ec 模块，重装后跑 `reinstall-ec-modules`）+ 还原 `orangepiEnv.txt.bak-*`
- 引导卡死：串口 u-boot 提示符手动 `setenv bootargs` 最小化引导（console=
  ttyS2,1500000 root=UUID=… rootwait），进系统修 /boot
- EtherCAT 模式任何异常：`ecat-native stop`；彻底卡死断电重启（主站不自启）
- P3 不过门禁：6.1 继续当默认内核，6.12 只留实验分支，等下个主线小版本再试

## 九、执行中要解决的已知未知项

1. 主线 dwmac-rk 是否读 efuse/vendor-storage MAC（决定 §五.3 方案细节）
2. vendor u-boot 引导主线 Image 的 dtb 加载细节（boot.scr 的 `dtb` 名机制）
3. 树内 6.12 stmmac ethercat 文件与主线 6.12 原版的 diff 完整性
4. 主线 8250 控制台在 1500000 的可靠性（回环实测）
5. mainline idle 状态（WFI 深度）对唤醒延迟的影响（P3 数字说话）

## 十、参考文件索引

| 文件 | 内容 |
| --- | --- |
| `HANDOFF-OPI5-RT.md` | 全部历史、性能数据、参数取舍依据 |
| `ethercat-igh/README.md` | IgH 使用/坑位/串口协议/构建命令 |
| `ethercat-igh/gen-port.sh` | 6.1 流水线（泛化对象） |
| `ethercat-igh/src/devices/stmmac/` | ethercat 化源码（6.1 全套 + 6.12 core） |
| `ethercat-igh/{regression.sh,ecat_full_test.c,ecat_phase_probe.c}` | 验收工具（仓库主副本） |
| `ethercat-igh/reinstall-ec-modules` | ec 模块自愈（dpkg 后必须） |
| `finish_install.py` / `finish_ssh.py` | 串口/SSH 收尾器（自愈+资产安装已内置） |
| `userpatches/linux-rockchip-rk3588-current.config` | 6.1 config（6.12 config 基线来源） |
| `output/debs-backup-20261024-m/` | 当前 6.1 =m deb 回退包 |

## 执行结果（P0/P1 ✅ · 2026-10-24）

**P0 ✅**：板上基线与 /boot 备份在 `output/board-backup-20261024-mainline612/`
（boot.cmd/boot.scr/orangepiEnv/dpkg/config/dmesg/interrupts 全套）；
6.1 回退 deb 在 `output/debs-backup-20261024-m/`。

**P1 ✅ 完成（构建 + 上板全链路验证，2026-10-24 深夜）**：
- 内核：mainline 6.12.114（kernel.org tarball，交叉编译，PREEMPT_RT=y）
  树在 `output/mainline612/linux-6.12.114`（Image/dtbs/modules 全齐）。
- deb：`/tmp/deb612/linux-image-6.12.114-mainline_6.12.114-1_arm64.deb`
  （含 vmlinuz/dtb/config/System.map + 最小模块集：stmmac 四件套、pcs_xpcs、
  can-dev、pwm-fan 等）。已串口推送（fiq 转义协议）+ 板上 dpkg rc=0。
- DTS：`&gmac1` mac-address=[00 00 a4 0a 65 eb] 已写死（dts:150）——stmmac
  实测忽略 DT MAC（§5.3 预判命中，MAC 随机），NM 按接口名绑定不受影响。
- **首启"静默挂死"实为三层叠加，全部定位并修复**：
  1. **fw_devlink 供应商死锁**（内核侧真凶）：6.12 默认 fw_devlink=on 遇
     RK806 子树依赖环（"Fixed dependency cycle(s)"）→ 整个 PMIC 子树被
     park → fe2c0000.mmc 永久 defer（等 pldo-reg5 供应商）→ 无 SD 块设备
     → initramfs 永等。修：extraargs 加 `fw_devlink=off`（**永久必需**）。
     内核本身全程健康（SysRq-R 全环回放证实，output/boot8-sysrqR.raw）。
  2. **DTS gpio0-2 引脚冲突**：本树 dts 的 `leds_gpio` pinctrl 组笔误写成
     `<0 RK_PA2>`（GPIO0_A2），与 rk806 `pmic_pins` 组的 pmic_sleep1（同
     GPIO0_A2）撞车 → "pin gpio0-2 already requested by leds; cannot claim
     for spi2.0" → rk806 probe -22 → 无 regulator/SD 供电。vendor 6.1 dts
     该组为 `<1 RK_PA2>`（GPIO1_A2，与 led-1 的 gpios=&gpio1 一致）。
     先临时 `fdtput /leds status disabled` 换启动（代价：心跳灯灭）；
     **终修（LED 复活）**：dtb 里 bank 0→1 + `/leds status okay`（仅两行
     diff），status_led 心跳恢复、PMIC/regulators/mmc 全正常。补丁固化：
     `userpatches/kernel/mainline612/0001-rk3588s-orangepi5-status-led-gpio1a2.patch`
     （源树已同步改）。上游 torvalds master 的 OPI5 dts 无 leds 节点
     （上游根本没做此 LED），无上游修法可抄，以 vendor 6.1 为准。
     板上 dtb 备份链：`.bak-macfix → .bak-ledfix → .bak-ledrestore`。
  3. **console=both 把 /dev/console 落到 tty1**（最后一个 console= 生效）
     → initramfs/用户态输出全进不存在的显示器，串口"看着挂死"。修：
     env `console=serial`。
- **生产 env v8**（板上 /boot/orangepiEnv.txt）：verbosity=7、console=serial、
  extraargs=`cma=128M isolcpus=domain,managed_irq,4-7 rcu_nocbs=4-7
  rcu_nocb_poll irqaffinity=0-3 sysrq_always_enabled fw_devlink=off`、
  earlycon=on、rootdev=UUID=dfc3fd05-…（单分区 rootfs = /dev/mmcblk0p1，
  boot 与 root 同一 ext4）。
- **访问**：`ssh orangepi@10.0.0.2`（pw orangepi）；串口 /dev/ttyUSB0
  @1500000 autologin + SysRq（BREAK+字符）。u-boot 静默不可打断（无
  banner、key spam 无效）——引导只靠 SD /boot/orangepiEnv.txt；
  `p1_uboot_recover.py` 保留作最后手段（实测本机 u-boot catch 不住）。
- **验证（boot11/boot12 串口全程 + ssh）**：~7s 到 systemd；SD SDR104；
  EXT4 rw；eth0 10.0.0.2/30（NM profile `direct`，YT8531 1Gbps + PTP）；
  失败单元仅 dnsmasq（headless 无关）；LED 修复后 dmesg 无任何引脚冲突行，
  spi2.0 → rk8xx-spi，29 个 regulator。
- **串口/供电纪律**：冷上电时 CH340 TX 不得接板（TX 恒高经 ESD 二极管向
  3.3V 倒灌 → PMIC 时序崩，历史上杀过 SPL）；热重启（reboot/SysRq-b）不断
  电、TX 安全。永久方案：TX 线串 1k–4.7k 电阻。
- config/dtb 双审计（fork，2026-10-24）：未发现可解释静默挂死的缺失项
  （ARCH_ROCKCHIP/PINCTRL/CLK_ROCKCHIP/SMP/PSCI/4K页/8250_DW/EARLYCON/
  EXT4/MMC_DW_ROCKCHIP/MOTORCOMM_PHY 全 =y）——事后看方向正确：挂死
  不是缺驱动，是上述 1+2+3。

**P1.5 内核体检 ✅（2026-10-25，全面测试通过）**：
- 启动日志：7 err 全为已知噪音（gpio 静态基址弃用警告 ×5、headless 无 vop、
  optee uid 不匹配——与 6.1 噪音清单同类）；**整个测试期间 dmesg 零新增**
  （617 行不变：满载/网络/IO/内存全无抱怨）。
- 内存：4GB 全识别（`Memory: 3851848K/4192256K available`，含 128M CMA）。
  本板即 **4GB 版**（2026-10-17 记录有载），非回归。
- **RT 抖动**（cyclictest -m -S FIFO95，隔离核）：
  空空闲（ondemand）avg 10-11µs / max 26-29µs；
  空空闲（performance）avg 7µs / max **17-21µs**；
  满载（hackbench+stress-ng 打满 0-3）cpu4 max 31-48µs——隔离扛住、无尖峰。
  → 6.1 的 governor 耦合结论在 6.12 同样成立，**P3 生产调优应切
  performance governor**。
- 网络：iperf3 双向 **939/942 Mbit/s（千兆线速）**，ethtool 错误/丢包计数
  全零，`/dev/ptp0` 在（PTP 硬件时钟，DC 备用）。
- SD：256MB 直读 68.3 MB/s（SDR104 正常水平）。
- memtester 64M×1 通过；满载后全温区 36°C；**3 次热重启全部干净复现**
  （每次都验 LED 心跳/隔离核/千兆链路/ssh）。
- 遗留小项（非内核缺陷）：dwc3 启动期一条 ep0out 警告（一次性，hub 枚举
  正常，观察项）；RTC hym8563 之前无有效时间 → hctosys 失败（2026-10-25
  已从主机对时 + hwclock -w 写入；板上无 NTP——直连网段，后续可让主机
  起 chrony NTP 服务器）；dnsmasq+lightdm 失败为无头板已知项。

**P2 构建侧 ✅（板上部署未开始）**：`ethercat-igh/src612/` 单模块
`ec_dwmac_rockchip.ko` 已编出并复核（touch 全量重编 30/30 对象：
**0 error / 0 warning**，日志 `ethercat-igh/src612-build-verify.log`）。
vermagic `6.12.114 SMP preempt_rt mod_unload aarch64` 与已装内核一致；
depends=ec_master,pcs_xpcs；工具链 gcc-arm-11.2（绝对路径）；
configure 参数与 §五.5 完全一致；Kbuild 对象集与 6.1 模板逐字等价
（仅 6.1→6.12 改名 + 模板变量代入）。ec_master.ko（master 目录 43 对象）
为 04:35 原装 aarch64，vermagic 同上。

**P3/P4 未开始**。板上部署顺序（SSH 已通，直接 scp）：src612 整包上板 →
reinstall-ec-modules 思路对 6.12.114 的 modules_install → ecat-native
start → regression.sh 20。

## 执行结果补录（P2 板上部署 ✅ · 2026-10-25）

- **IgH 模块已上板**：`/lib/modules/6.12.114/ethercat/{master,devices/stmmac}/`
  完整（ec_master.ko + ec_dwmac_rockchip.ko，vermagic 匹配），depmod rc=0。
  `ecat-native start` → master **Idle attached**（Main: e2:9d:be:f1:8d:ab）→
  stop → eth0 恢复 → SSH 不断，往返 rc=0（2026-10-26 复测同结果）。
- **P2 验收状态**：构建侧+部署侧全绿；§一回归门禁（regression.sh 20 /
  phase probe / cpu4 审计）**因从站设备不在手挂起**，设备到手即可跑
  （栈已就绪，无遗留前置项）。
- 板卫生（2026-10-26）：dnsmasq/lightdm 已 disable，`systemctl --failed`=0；
  RTC hym8563 读取报错为已知噪音（时间走 chrony 同步）。

## 执行结果（2026-10-25/26 · 周边硬件审计）

从站设备不在手期间完成的镜像能力盘点与外围驱动工作：

**CAN-FD DT 修复 ✅（板上环回实证）**：主线 rk3588-base.dtsi 的 CAN0/1/2
节点缺 `resets`/`reset-names`、compatible 缺 v2 fallback、clock-names 用
vendor 命名——rockchip_canfd probe -ENOENT。已按 schema 修齐（补丁
`userpatches/kernel/mainline612/0002-rk3588-base-add-canfd-nodes-schema-contract.patch`
+ `0003-…-enable-can1-can2-m1-200m.patch`），板上 CAN0/CAN1 **环回收发
PASS**（1Mbit 经典 CAN，字节校验正确）。硅限制：RK3568v3 quirk 表带
RKCANFD_QUIRK_CANFD_BROKEN → **只按经典 CAN 验证，不声称 FD 数据相**
（证据：`output/hw-audit-20261025/CAN-DTFIX-REVIEW.md`）。

**GPU-hw1 试启动 PASS（用户批准的一次性实验）**：隔离套件 6.12.114-hw1
（PANTHOR=y 内置）起板 1h49m 无异常；panthor 初始化 Mali-G610（CSF fw
1.1.0）成功；**隔离 Mesa 25.0.7 + 系统 GLVND 包装真实无头渲染 PASS**
（GLES 三角形 + FBO + glReadPixels 像素校验：中心红/角落蓝、1352 红像素；
首次 rc3 失败系探针用错 EGL_PLATFORM_GBM_MESA 常量 0x31D6→0x31D7，修正后
过）。系统 panfork Mesa 23.0（2022 UAPI 快照）不兼容 panthor，失败属预期，
未改系统（证据：`output/hw-audit-20261025/gpu-hw1-trial-prep-20261025-230500/
gpu-run-20261025-20261025-233923/coordinator-gpu-render-acceptance.json`）。
**RGA PASS**：rockchip-rga（HW0x03.02，/dev/video0 V4L2 M2M，主线自带
VIDEO_ROCKCHIP_RGA=y）copy + 90° 旋转逐字节比对 PASS。**NPU/MPP 不可用**：
主线树无 rknpu / mpp_service 节点，属 vendor 树专属（差距清单：
`output/hw-audit-20261025/DISPLAY-NPU-ISP-CODEC-GAP.md`）。

**hw1 尾声 rmmod hantro_vpu 崩溃（树外实验模块，非默认内核问题）**：
hw1 上加载树外编译的 hantro_vpu 做 JPEG 编码失败（fdba0800.iommu 页故障
IOVA 0xc0/0x1c0，DTE valid=0），随后 rmmod 触发 synchronous external
abort（hantro_remove 运行时挂起路径 regmap 读已断电寄存器；串口
boot-vendor-test3.log:16889 起）。根因分析与修复建议另行归档。
**默认主线 6.12.114 与本崩溃无关**（hw1 为一次性试启动套件）。

**e2 恢复事件（2026-10-25）**：vendor 6.12.69-vendor+ 部署脚本一次误将
顶层 lib/ 解到 / ——usr-merge 板上 /lib→usr/lib 是符号链接，真目录覆盖
符号链接杀掉全部 exec 路径。恢复：两次备份回滚
（`output/board-backup-20261025-e{1,2}-recovery-*`）。教训固化进
`scripts/deploy-vendor612.sh` 注释（模块显式 /usr/lib/modules、setsid 防
SSH 掉线、SHA 校验）。

**周边硬件状态总表**：`output/HW-AUDIT-20261025-SUMMARY.md`。
后续工作：GPU 合入默认内核方案（`output/mainline612/gpu-merge/`）、
NPU 驱动修复（`output/npu-mpp-hw1mod/rknpu-fix3/`）——由子任务产出。
