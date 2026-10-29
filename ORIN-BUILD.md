# Zero3W 在 Jetson Orin AGX 上的构建（默认入口）

本次跨仓续作与剩余停点见 [A733 续作汇总](review-20261030/CONTINUED-RESULTS.md)。


## DWC3 gadget RT 项关闭与缓解正式化（2026-10-29 UTC 21xx / 本地 10-30 凌晨，最新）

- **结论（无内核补丁，明确停点）**：acl6 上成对 pinned/unpinned 满载对照
  （临时 ACM+NCM gadget，自检过的单进程采样器）：unpin 时硬件把 IRQ78 全部
  投递单核，线程+softirq 跟随串行化——小核（A55）0.285→1.327 ms/int、吞吐
  2194→755 Mbps；A733 异构（CPU0-5=A55、CPU6-7=A76）是实测混淆因素（未隔离
  量化）。hardirq 均值 0.4µs 可忽略；forced-thread primary 链 1.6%。**无
  单函数热点数据，不能排除/证实 gadget.c 的 DEPCMD 轮询等路径为热点；IMOD
  本轮证据不足（未尝试，非"永远无收益"）；未找到可安全证明的最小驱动修复，
  不等于"已证明无 driver bug"。** 详见
  [CONTINUE-20261030-PM-DWC3-RT-CLOSE](e902/doc/e902/CONTINUE-20261030-PM-DWC3-RT-CLOSE.md)。
- **缓解已正式化进镜像构建**：`userpatches/overlay/zero3w/zero3w-usb-irq-pin.sh`
  + `.service`（守卫：IRQ78 精确为 dwc3 且 CPU6 在线，否则无副作用等待；
  builtin read 无 fork 风暴），`Zero3wTweaks()`（仅 orangepizero3w）安装
  enable、失败传播构建失败。板上正向验收：备份
  `/root/usb-irq-pin-backup-20261029T220352Z/`，新文件 hash 与 Git 一致，
  手动钉 CPU0 后守护首周期主动恢复 aff=40 + 线程 CPU6 并保持。
  **不声称**：新完整镜像已组装/冷启动验证；Buildroot（tina-zero3w）侧未
  集成未验证。
- 测量/集成证据：`~/.local/state/zcode-build-host/a733-codex-20261030T1740Z/dwc3-rt/`
  （REPORT.md v2、results.json v2、originals/ v1、fixture、logs）。

## 当前 Zero3W 板上状态（2026-10-29T19:59Z / 本地 10 月 30 日，acl6 = 0045+0046）

- **板上正在运行**：`6.6.98-rt58-sun60iw2 #11`（acl6，含 CE 补丁 0045 RNG
  长度/错误契约 + 0046 HMAC setkey 清块/RFC2104 长密钥折叠），普通 deb
  更新安装并重启，**未刷 SD/boot0/SCP/DTS**。boot_id
  `e6b50e20-f681-40c3-a652-7742f10ea309`，运行内核 GNU build-id
  `99ae36d95b3fc8ba488f52faf9e3fbd31e643d0c`（已与 /boot/vmlinux 内嵌
  note 比对一致）。
- **包位置**：Orin
  `/home/zyi/zero3w-build/output/ce45-20261029T193049Z/linux-image-current-sun60iw2_1.0.2+ce4.acl6_arm64.deb`
  （SHA `c66d3565…`；新 Image `fc159cc6…`、新 System.map `8265164b…`；仅
  config `706361e6…` 与 acl5 逐字节一致）。源补丁在 Zero 仓 commit `c4ca20a`
  （0045/0046 + 复用工具）。回退：板
  `/root/kernel-backup-pre-acl6-20261029T193554Z/`（含**已核实版本**
  acl5 deb `33ed51d3…`、/boot 与模块索引备份、HASHES 24/24；初次脚本的
  acl5-fallback 错标已更正留证），独立串口 ttyUSB2 可用。
- **acl6 板验（全部实测）**：HMAC setkey 探针 16/16（65/128/131B key 修
  复后与 RFC 软件 oracle 全 match；pre-fix 为 mismatch/ENOMEM，缺陷在
  acl5 复现留证）；hash KAT v8 239/0/1 历史预期 skip，无回归；ce-rng-diag
  v2（编译期 UTS 身份闸门 + trng dlen=1 安全契约闸门 + probes=1 显式
  opt-in）PASS：超限/对齐超限全部 -EOVERFLOW 且零写入、8180/8192 rc==0、
  dlen=0 rc=0；AF_ALG rng 功能 128/64B 精确；短功能回归：GPU
  glmark2-es2-wayland validate Success（GL_RENDERER = zink/PowerVR BXM，
  非 llvmpipe）、AR0234 H264/H265 各 30 帧 VE 编码 rc0、NPU 双图 golden
  SHA `64d7acd8…`/`4148e358…` 精确一致；0 内核 WARN/BUG/Oops；诊断模块
  全部卸载、ar0234 服务恢复 active。
- **蓝牙 LE 复核**：BlueZ/内核扩展扫描实测发现多个设备，旧“固件不支持扫描”
  结论撤回；传统 hcitool 路径被拒的具体原因仍未定，LE 连接未测。
  见 [复核结果](review-20261030/BT-LE-RESULTS.md)。
- **工具与报告**：`scripts/rc/ce-hmac-setkey-probe-v1.py`（pre/post 双模式）、
  `scripts/rc/ce-rng-diag-board.c` + [README-ce-rng-diag.md](scripts/rc/README-ce-rng-diag.md)
  （构建/身份重绑/装卸说明）、[README-ce-hash-kat.md](scripts/rc/README-ce-hash-kat.md)；
  完整证据/报告在
  `/home/zyi/.local/state/zcode-build-host/a733-codex-20261030T1740Z/ce-followup/`
  （REPORT.md / results.json；含 pre-fix 复现、host ASAN/提取测试、逐步 hash）。
- **未验证/未修边界（不得外推）**：0044 的 MMC DMA 停止条件与 DRDY 实板
  问题仍按 [CONTINUE-20261030-PM-RT-MMC](e902/doc/e902/CONTINUE-20261030-PM-RT-MMC.md)
  与审查 commit `cc33064` 的边界保留，本轮未触碰、未声称已修；同 tfm
  rekey stale-tail 缺陷经 6.6 crypto 核心 AF_ALG 限制不可达，仅 host 提取
  测试+审计定性；crypto_rng_generate 返回 0 的修正在板上以 rc==0 断言间接
  实证（algif_rng 对正返回本就容忍）；既有未修：`ce_trng_get_random()` 的
  map/unmap 方向不配对与 timeout 路径缺 unmap + `dma_pool_free` 双释放、
  未检查的 `dma_map_single()` 返回值、CE ERR 寄存器未转请求错误；PRNG/TRNG
  统计质量与熵强度未认证。诊断/测试用 af_alg/algif_hash/algif_rng/
  ce-rng-diag 均临时加载卸载，未入 /lib/modules。

## 当前 Zero3W 交付与板验（2026-10-30，acl5，被上方 acl6 状态接续）

2026-10-30 续测（详见 [CONTINUE-20261030-PM-RT-MMC](e902/doc/e902/CONTINUE-20261030-PM-RT-MMC.md)）：

- **acl5 内核上板**：`output/mmc-pm1/linux-image-current-sun60iw2_1.0.2+ce4.acl5_arm64.deb`
  （SHA `33ed51d3…`），运行 build #10；含 0044 sunxi_mmc 死等待修复
  （`wait dma hold bit clear timeout` 在传输中挂起/恢复场景 3-4 条 → 0 条；
  所审日志中的触发点为恢复后的 SDIO 重调谐）。
  模块 payload 与 acl4 一致；GPADC 0043 补充模块沿用（vermagic 不变）。
- **异步 PM 分层验收补齐**（acl4 #9 上测）：pm_async=1 的 freezer/devices/platform
  全 PASS；s2idle 真挂起 PASS；deep 真挂起 + 5 连发 PASS（GNOME 全开，无需摘
  plymouth/停 gdm3）。
- **RT 节流根因 = irq/78-s-dwc3**（dwc3 gadget 中断线程 FIFO50 在 CPU0 满载烧
  79% 单核）。缓解已持久化板上：`zero3w-usb-irq-pin` 服务把 IRQ78+线程钉 CPU6，
  45 秒满载窗口未见节流采样点；该项已于 2026-10-29 UTC 夜关闭（复核校准 +
  缓解正式化进镜像构建，无可证明最小驱动修复），见顶部 DWC3-RT 状态块与
  [DWC3-RT-CLOSE](e902/doc/e902/CONTINUE-20261030-PM-DWC3-RT-CLOSE.md)。
- **蓝牙 LE（旧定性已撤回，acl6 上复核通过）**：`btmgmt find` 经内核扩展扫描
  路径成功发现多个 LE 设备；启用/关闭均成功，测试后已恢复。传统
  `hcitool lescan` 路径仍返回 0x0C，其具体状态原因未定；不能据此判断固件
  缺少 scanner，也无需为当前正常的 BlueZ 扫描更换固件。真实 LE central
  连接仍未测。见 [蓝牙复核](review-20261030/BT-LE-RESULTS.md)。
- **GPIO/UART/SPI 补测**：acl5 上 UART2 三档回环、PB0/PB1 与 PE2/PE3 双向
  GPIO 电平/边沿/时间戳通过；SPI3 从 187.5kHz 边界至 16MHz 的受测档位回显通过。
  PE1/PE3 未观测连通，数据与 19↔21 连线相符；用户所述 21↔23 的实物位置仍待核对。
  见 [lane2 实板记录](e902/verify-logs/lane2-20261029T1757Z/REPORT.md)。
- **0044 与 DRDY 独立复核**：超时日志消失不证明异常路径 DMA 已停止。
  0044 的复位完成/unmap 边界仍开放；DRDY 共享中断与跨核读取未实板验收，候选均未应用。
  见 [审查报告](review-20261030/REPORT.md)，不据此扩大为整套底层已修复。

## 历史：Zero3W 交付与板验（2026-10-29）

后续E902续测更新：正式SCP身份、运行代码、100Hz软件tick、24MHz共享计数器与清醒态RTC
IRQ已测；之后Linux `pm_test` 准备流程曾失联。用户重新上电后已恢复，三个串行准备层通过，
并修复/安装GPADC PM补充模块包；原失联根因及真正deep尚未锁定/通过。
新补充包与复现见 [恢复及GPADC修复](e902/doc/e902/RECOVERY-20261029-PM-GPADC.md)，
原acl4镜像保留；新整合副本在 `/home/zyi/zero3w-acl4-gpadcpm1-delivery-20261029T1310Z/`，
SHA256为 `87356d0b532a5824553f175d0e6aafb588c89a96a12c6336549bf6fbd91996e7`，严格只读QA53/0、
addon QA7/7通过，未刷卡/未整镜像启动。原始事件见 [E902当前验收](e902/doc/e902/VALIDATION-20261029.md)。
下列acl4镜像QA/先前回归证据保留；本次未改内核Image/SCP/整镜像、未重刷介质。

用户已改为当前 Codex 模型直接执行；旧外部 CLI 会话和自动重试服务已退役。
重型构建仍只在 Orin `zyi@192.168.55.1` 的 arm64 容器中执行，最多 4 jobs。

- Zero 板上已普通安装并正常重启到 `1.0.2+ce4.acl4`，内核仍为
  `6.6.98-rt58-sun60iw2`，GNU build-ID
  `6287ca929d5ddc6a332d614578ec62d2911c7c31`，boot-ID
  `e86870d1-1a8a-4cf0-beca-0ca5668345d6`。运行内核与包、启动文件分别核验。
- 新修复：0040 的 CE 大 SG/错误传播、0041 的 UART-NG 设备名、0042 的 HMAC
  完整密钥块 DMA 映射。0042 SHA256
  `7efa2591e4206ff2d6a36eab083c533e968f3600b3666048af865da832058061`。
  原 30B 密钥在 acl3 复现错误，等价补零 64B 密钥 160 项通过；acl4 两组均
  160 项通过。硬件读取完整 64B 密钥块，map/unmap 三处现统一覆盖该范围。
- acl4 板验：哈希小输入 224/224、大输入 80/80；冻结硬件算法 10 PASS，
  默认软件 GCM 25 PASS（3 个历史预期 SKIP 如实保留，硬件 GCM 仍关闭）；
  没有新增内核 WARN/BUG/Oops。KAT 换算法时释放复用 parent，避免占满 4 个
  硬件 flow；同算法的多次 accept 仍实际复用 parent。AF_ALG 诊断模块临时
  加载、测试后卸载，未加入产品模块目录。
- UART2 真正 detach（ttyS2 消失）/rebind 后 9600、115200、1M 共 6 项回环通过，
  SPI3 3 项通过；GPU PowerVR/Zink validate、NPU 两图 golden、AR0234 的
  H.264/H.265 各 30 帧真实 VE 编码均通过，相机服务已恢复。
- 蓝牙：无延时 L2CAP 10/10；间隔 1s 的裸 echo 仍由对端以 0x13 断开，
  板侧监控未见本地 disconnect 命令。随后基于现有配对、要求认证的 RFCOMM
  直接通道，两端实际 19 帧 / 每方向 9,331B 校验一致，持续约 22.8s，含 8s
  空闲后继续通信；自己的 socket 已关闭。临时自定义 BlueZ Profile/SDP 方案
  未建成链路，不计 PASS；不扩大为所有蓝牙服务/音频/HID/长期稳定性验收。
- Orin 新镜像目录：`/home/zyi/zero3w-acl4-delivery-20261029T0442Z/`；
  `images/Orangepizero3w_1.0.2+ce4.acl4_ubuntu_noble_desktop_gnome_linux6.6.98.img`
  共 7,990,149,120 B，SHA256
  `8aea5c570b7cd3223e7d1224afb7ed2da4c2b05e3f0562ffbf2bba76f0320ffd`。
  只读离线 QA 53 OK / 0 FAIL，sidecar 校验通过。**该完整镜像未刷卡启动**；
  板验对应普通包更新，不能替代全镜像启动验收。
- 内核包在该目录 `inputs/` 及 `/home/zyi/zero3w-build/output/acl4/`：
  `linux-image-current-sun60iw2_1.0.2+ce4.acl4_arm64.deb`，SHA256
  `c42d2b0428c514638d0026d37e7ceecc168e334a33ec6ce8df522a85826ede77`。
  raw Image `3b833c57d6ebd14bde22bc36e13d68ebec177682d58c99226c2f0a6089ff1eb5`；
  config `706361e65a699be7f6ed34d90cafdaf66917cf1db271b3de4ef5cc3cffbf0aad`。
  322 个包内 .ko、DTB、配置与 Module.symvers 均复用并校验一致；完整 ELF
  用 readelf 验证，`/boot/vmlinux-*` 是 raw Image，不能对它使用 readelf。
- 实际增量命令（既有准备树，0042 应用在 acl3 后）：
  `make ARCH=arm64 CROSS_COMPILE= LOCALVERSION=-sun60iw2 -j4 Image`，使用
  `zero3w-gpu-fix` 容器原生 GCC 11.4。不要猜一个不存在的 toolchain 前缀。
  包由 `scripts/rc/make-kernel-ce-deb.sh` 在 acl3 包上只替换 Image/map/config，
  maintainer scripts 保持相同。现场和脚本保留在本机交接根
  `direct-20261029T0419Z/`；原 acl2/acl3 包和板上 `/root/kernel-backup-pre-acl4-*`
  回退备份均保留。
- 镜像基底为下方 CE4 Zero 镜像（8cd88d2f…），仅更新内核和已验证 NPU
  launcher/shim。实际运行入口为新交付目录 `run-image-updater-acl4.sh`，
  dry-run 后 execute；固定容器 ID `ad1f0186…`、根只读/无网络、基底与输入只读，
  只挂载新镜像目录和 checkpoint 为可写。Orin /boot 三个见证文件前后 SHA 一致。
  六个历史 depmod 生成索引的 dpkg MD5 差异保留并明确列于 updater 结果；
  实际内容与基底相同，没有伪造索引或修改表来隐藏差异。
- 下方 A7Z CE4 的“从未刷写”等表述仅为历史。A7Z 最新 HW-r1 正确基线
  来自 `508bacd` 的 LPDDR4/USB/boot0 适配，镜像 SHA `271b7b0b…`。
  当前另一个聊天“检查 A7Z 底层与 FT232H”正处理它的 SD 卡；本轮不占用该卡、
  标准 FTBUS9J4 串口或 A7Z 构建树，未把旧 SDIO 配置混回 HW-r1。

下方保留历史构建过程，当前结果以上述及交付清单为准；附件缺失项、蓝牙完整
数据通道与全镜像冷启动的状态见当前交接状态，不由离线 QA 推导硬件通过。


> **历史交付（CE4，2026-10-28）**：Orin `/home/zyi/rc-delivery-20261028T140601Z/`。
> 两镜像均 7,990,149,120 B，**均未刷盘**；Zero
> `images/Orangepizero3w-RC-ce4/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img`
> SHA256 `8cd88d2f10dbc3432d2a917fb3bbbf6a20b69df35a231ff104acfb9b6d76ac75`（strict QA 51 OK / 0 FAIL，evidence 125）；
> A7Z `images/Cubiea7z-RC-ce4/Cubiea7z_1.0.1_ubuntu_noble_desktop_gnome_linux6.6.98.img`
> SHA256 `4e48785a75f70bce09b4d433b0249d166efd8be10e0109d270420a38a700417e`（strict QA 45 OK / 0 FAIL，evidence 138）。
> **旧 RC-ce3 两镜像（default GCM 失败）已 quarantine、不交付**；文末 RC-ce3 节仅作历史。
> 细节见下方"当前 CE4 交付"节。

本机（x86）上的 Docker/QEMU 构建流程已过时，仅作历史保留，**默认不再使用**。
默认重型构建主机固定 Jetson Orin AGX；当前已验证的执行环境是 Orin 上的 arm64
容器。规则总览见仓库根 `AGENTS.md`。

## 当前 CE4 交付（2026-10-28，权威）

- 交付根（唯一）：`/home/zyi/rc-delivery-20261028T140601Z/`
- 镜像（各 7,990,149,120 B，**均未刷盘**；同目录 `.img.sha`）：
  - Zero：`images/Orangepizero3w-RC-ce4/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img`
    = `8cd88d2f10dbc3432d2a917fb3bbbf6a20b69df35a231ff104acfb9b6d76ac75`
    （sidecar 内容即该 SHA；strict QA **51 OK / 0 FAIL**，`QA_FAIL_FLAG=0`，evidence 125）。
  - A7Z：`images/Cubiea7z-RC-ce4/Cubiea7z_1.0.1_ubuntu_noble_desktop_gnome_linux6.6.98.img`
    = `4e48785a75f70bce09b4d433b0249d166efd8be10e0109d270420a38a700417e`
    （`.img.sha` 内容即该 SHA，sidecar 文件自身 SHA `d73e28676c68de4bb53574541dca0b87f4afb49e225dbc77bb86008ecb9be13d`，evidence 139；
    strict QA **45 OK / 0 FAIL**，`QA_FAIL_FLAG=0`，evidence 138）。
- kernel deb（`kernel-debs/`，full SHA）：
  Zero `linux-image-current-sun60iw2_1.0.2+ce4_arm64.deb` =
  `4b2636b16ecc6c752a8e4d61f846faedd079aaa068dfbc4efdeefab2a2e2eecc`；
  A7Z `linux-image-current-sun60iw2_1.0.1+ce4_arm64.deb` =
  `2b8a4837e8fa94e9f70c0c91707cbd836d7bc7e2326d4323c2f06995fa9d3950`。
- uImage：Zero `4cfca19c…e972c215`、A7Z `cfe348eb…4ea0af`（各内核构建 artifacts，
  非交付根内核 deb 的附带文件；SHA 见上）。两板 raw Image / config / P1 独立：
  Zero Image `31643c6c…`、config `d18d9b85…`、P1 `192ec1c1…`；A7Z Image
  `a545ca66…`、config `ff930a56…`、P1 `071e1ef7…`（明细见
  `GCM-OPTION3-BUILD-RESULT` / `CE4-ZERO-IMAGE-QA` / `CE4-BOARD` 报告）。
- **CE hash SG 补丁入库（2026-10-29，源码级，未部署）**：CE v5 hash 路径
  SG 边界/大输入/错误传播修复已入两仓 userpatches：Zero
  `0040-ce-hash-sg-boundary-error-propagation.patch`、A7Z
  `0041-ce-hash-sg-boundary-error-propagation.patch`（同体，
  SHA256 `3ac6372ef41859e4715ba816ae73465cde41995579a271321b292fcfec79384d`）。
  已通过 **PRIVATE AArch64 gcc-11.4 compile-only gate（rc=0/0 warnings，
  POST 3 SHA 与批文件匹配；见 exec `CE-PRIVATE-COMPILE-RESULT.md`）**——
  私有编译不是运行验收。**板上仍是 acl2（ce4+P1a 链，未含该补丁）；
  正式 acl3 build/board/image 尚未开始/完成**。可复现板测工具（待板验）：
  `scripts/rc/ce-hash-kat-v8.py` + `scripts/rc/README-ce-hash-kat.md` +
  guardrail `scripts/rc/test_ce_hash_kat_v8_mock.py`（guardrail 不是板测）。
  旧 sunxi-uart.c remove 候选为本 kernel 死代码（板上实际 uart-ng，
  CONFIG_AW_UART_NG=y），不入产品；uart-ng 封闭路径由 exec 受控测试中。
- **UART-NG 命名修复入库（2026-10-29，源码级，待构建/待板验）**：Codex 源码
  定位现板 ENODEV 真实 NG 原因——`sunxi-uart-ng-core.c:1972` 在**已注册**
  平台设备 probe 期间改写 `pdev->dev.init_name`，使 dev_name()
  （device.h:858）返回 `uart-ng<N>`，unbind 经 bus.c:242
  `bus_find_device_by_name→device_match_name` 匹配 sysfs 名（2502000.uart）
  失败返回 -ENODEV。补丁 = 仅删除该一行（Zero 0041 / A7Z 0042，同体
  SHA256 `0e190168b77099dda9f586cfd877251b82f55f72b56097233869ebea2b8af8a6`；
  PRE `29237c6c…` → POST `de9329ca…`；snprintf/IRQ 名/tty 编号/DT aliases/
  console 参数/remove/DMA/clock/sysfs 全不动）。**Orin 正式构建会真实编译
  NG 与 CE；补丁效果待板验，不提前写 PASS**。注意：exec 此前的"closed 非
  DMA 恢复测试"与普通 UART data 6/6 是两件不同的事，不可混写。
- 源码补丁 commit：Zero 0038 `957fa34`；A7Z 0039 `1ce8aea`。safe updater 与其
  测试已入 Zero 权威仓 commit `5a1924c`：`scripts/rc/ce4_image_updater.py`
  `76173f73a134328b2b7af57e37fb2af50e429026b8b3199db13c2160e0d1d0d1`、
  `scripts/rc/test_ce4_image_updater.py`
  `6f06f2e2b097effd7b0f66572d11065b10a2315ef77a186d65400da760e2a013`。
- 构建实参：`make ARCH=arm64 LOCALVERSION=-sun60iw2 -j4 Image`（复用 Orin arm64
  container；首次遗漏 `LOCALVERSION` 的隔离构建未部署、未用于任何结果）。
  CLI 入口：`source /home/zyi/zcode.sh`（模型由该脚本配置；旧 deepseek.sh 等
  入口及其会话已退役、不可恢复）。
- A7Z 交付**复用 Zero `scripts/rc` 工具**（`qa-rc-image.sh` `60ff0b0c…`、
  `make-a733-mesa2507-deb.sh` `bed732d9…`）；A7Z 仓根换路径**不假定**工具存在。
- 镜像更新（A7Z 实测；Zero 已由 exec 完成）：隔离 container
  `--rm --privileged --read-only --network none --tmpfs /tmp`，最小 bind：
  新镜像目录 rw、`kernel-debs` ro、CE3 基底 ro、artifacts ro、rev3 工具 ro、
  checkpoint rw；**先 dry-run、再 `--execute`**。
  exec 实际命令见 `lanes/zero3w-deepseek-exec/deploy/a7z-rev3-run.sh`；
  Orin 上 rev3 工具当前文件名为 `ce4_image_updater.rev3.py`（`76173f73…`），
  交付 `scripts/rc` 的 canonical 以 `5a1924c` 为准（exec 终审同步，旧文件留
  backup）。**不要使用旧 unsafe bash updater，也不要把旧 967 工具当最新入口。**
  **2026-10-28T16:07Z 更新（源码轮，待 Codex 审 diff 与 rc）**：canonical 工具
  最小扩展支持后继版本（+ce4.aclN 白名单、opt-in `--expected-base-version`、
  opt-in launcher 三参自更新；原 33 测试全过 + 新 12 = 45 OK rc0）。新 hash：
  `ce4_image_updater.py`=`441690b8ef0dd9979cd6b1453c5f134eff53e0bee3090d2df4558f7cf03ed258`、
  `test_ce4_image_updater.py`=`029c9551242c42b18afa9c396b6296c1e92c4913c13fef883c1378a522efb46e`；
  **16:14Z CODEX-UPDATER-REVIEW 修订后现行值（commit 6b81a40）**：
  `ce4_image_updater.py`=`8a82d46a0369e366e60b44be90f91c3fe4dbb2d201fcc31e56f2364b182b003a`、
  `test_ce4_image_updater.py`=`2cedeeee2b78272c882f733ab4089414a19cdc7c7b6396110239ecc29b456140`（49 OK rc0）。
  上行 `76173f73/6f06f2e2` 为 CE4 历史交付记录，保持原字节不覆写。方案/args/
  测试 rc 见 lane 目录 FOLLOWUP-TOOL-REVIEW.md；exec 物理验证待 Codex 审核。
- 验收（现有 strict QA 未改）：容器内先用 `sha256sum` 核对 QA/packager/deb/img，
  再
  `qa-rc-image.sh <board> <img> <imgSHA> <ImageSHA> <configSHA> <P1SHA> <deb> <packager>`；
  `ro,noload` 只读挂载，全镜像 SHA 与 sidecar 双检。实际命令见
  `deploy/run-qa-zero-ce4.sh`、`deploy/run-qa-a7z-ce4.sh`。
- 验收边界（不得扩大）：Zero 仅做了 **uImage 文件级 test 部署**（GNU
  `5266f8beaf7270f8f7ea141fe83d4a8a31c7c019`、uImage `4cfca19c…`），
  **未在板上安装 ce4 kernel deb**；板上 KAT：V4 10 PASS / 1 预期 SS-GCM SKIP，
  default GCM 25 PASS / 2 个冻结脚本旧 placeholder SKIP（edge 实际覆盖并含
  EBADMSG）；新 GPU/NPU/AR0234/UART/SPI 短回归通过。A7Z **从未上板**。
  **硬件 GCM 仍关闭**，默认软件 `ctr`+`ghash`；不称全 DMA/硬件 GCM 修复。
  six generated module index 的 dpkg MD5 是 CE3 既有差异：保留原表、不隐藏，
  modules old/new 全一致、其余 static 全 PASS；strict QA 未改。
- 事故与清理：v2（unsafe）updater 曾把 5 个 A733 文件写到 Orin 宿主 `/boot`
  与 dpkg info；已清理并有只读审计、host witness 保存（evidence 107/109/110/133）。
  **不重述为"没有发生"，也不编造事故前 hash。**
- manifest：由 exec 在交付根生成 `SHA256SUMS-DELIVERY.txt`；manifest 自身 SHA
  以实际文件为准，本文**不预填**。

## 历史权威状态（2026-10-27，现由上方 CE4 交付取代 · Zero3W）

- **当前 Zero 新镜像（权威）**：Orin
  `/home/zyi/zero3w-ubuntu-desktop/output/images/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img`
  7,948,206,080 B，SHA256
  `8311de66d9cf065e40446f356d23c2eb99ef70fe23937fd0f22d8def83ff8b15`
  （同目录 sidecar `.img.sha`，构建器生成，`sha256sum -c` OK；
  组装容器 `zero3w-imgbuild-20261027` Exit 0 / 6min）。
- **内容**：新像已含 P1 `pvrsrvkm.ko`（192ec1c1）与 Ubuntu 品牌 BMP（8d2d）。
  **新像尚未刷写**：live 板仍运行旧像 + 已部署补丁/sidecar——live 实测
  （P1 build-id、GBM probe、s2idle 等）**不能**当作新像的整体验证。
- **交付清单**：`/home/zyi/.local/state/zcode-build-host/orangepi-build/lanes/zero3w-zcode-exec/DELIVERY-MANIFEST.md`（主 lane 正更新至 v3，以该文件为交付明细）。
- 原像目录**整体改名**（img 文件 basename 不变）：
  `/home/zyi/zero3w-ubuntu-desktop/output/images/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98_old-30e89ed4/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img`
  （30e89ed4…，7,952,400,384 B），同名 `.img.sha` 随目录。不删除。

## 历史交付【已被上方 8311 新像替代】：2026-10-25 locale-r2（9c080…，验收记录保留）

- **最终候选镜像**：Orin
  `/home/zyi/zero3w-locale-r2/output/images/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img`
  7,696,547,840 B，SHA256
  `9c080a66c3284a763764179a34c7014919ca5b73db700f0aec88563c0a4f15b5`
  （sidecar `.img.sha` `sha256sum -c` OK）。
- 独立 final-verification lane 严格验收 PASS=27 FAIL=0，VERDICT: ACCEPT
  （`/home/zyi/.local/state/zcode-build-host/orangepi-build/lanes/final-verification/RESULT.md`）。
- 源码：本仓 `zero3w` 分支 `bce9e7e`（构建工具）+ `396eefe`（冻结源）；实际输入
  导出与 hash 见交接根 `FINAL-DELIVERY.md` 与 `build-inputs-locale-r2/`。
- 下方 `zero3w-build/output/images/` 与 a62d 候选均为**历史记录**，不是当前入口。

## 远端与树

- SSH：`zyi@192.168.55.1`（密码不写入仓库；凭据见任务交接目录）。
- 隔离 Zero3W 源树：`/home/zyi/zero3w-build`（由本仓库 `zero3w` 分支
  `51f3c61` + 冻结白名单工作树快照 rsync 而来；两者分开核对，不假定
  字节一致）。
- 产物（历史）：`/home/zyi/zero3w-build/output/images/`（a62d 等旧候选；
  当前终候选在顶部"当前最终交付"）。
- Orin 容器镜像：`orangepi:latest`（arm64 jammy）；历史 x86 容器
  `5e03b6989ea7` 只是保留现场，不是构建入口。

## 已验证的完整命令（历史实际命令，仅证据；新复现用下文"容器名预检与安全续建"）

```bash
ssh zyi@192.168.55.1
docker run -d --name zero3w-native-build --privileged \
  -w /root/orangepi -v /home/zyi/zero3w-build:/root/orangepi \
  --entrypoint /bin/bash orangepi:latest \
  -c 'git config --system --add safe.directory "*" || true; \
      exec env IGNORE_UPDATES=yes ./build.sh a733-noble-desktop \
      CTHREADS=-j4 CLEAN_LEVEL=oldcache PROGRESS_LOG_TO_FILE=yes'
docker logs -f zero3w-native-build
```

- 一次一个大构建；`CTHREADS=-j4` 上限。
- `CLEAN_LEVEL=oldcache` 保留 rootfs 缓存与 debs；`IGNORE_UPDATES=yes`
  减少联网。preset `a733-noble-desktop`（Noble + GNOME，`DEST_LANG=en_US.UTF-8`）。

## 可复用材料（已核实）

- 1.0.2 内核/DTB/headers/u-boot debs（`output/debs/`，0031 补丁已入，
  vermagic `6.6.98-rt58-sun60iw2 SMP preempt_rt`）——**已验证且相关输入
  未变直接复用；只有已证实缺陷或相关输入变化才重新编译**。
- rootfs 缓存 `external/cache/rootfs/noble-gnome-arm64.f3b785cd….tar.lz4`。
- GPU vendor 材料 `external/cache/sources/sun60iw2_packages`（153M）与
  `external/cache/debs/arm64/`（wiringpi/overlayroot/usbmount/layout_switcher）。

## Orin 容器专项兼容（已在源树 `scripts/image-helpers.sh` 落修复）

容器 `/dev` 是隔离 tmpfs：`losetup -P` 在宿主 devtmpfs 创建的 `loopXpY`
分区节点不会出现在容器内（宿主 loop 模块 `max_part=0`，节点为 ext devt）。
`check_loop_device()` 已加 sysfs 回退：仅 `CONTAINER_COMPAT=yes` 且精确
`/dev/loopN[pM]` 路径，从 `/sys/class/block/<base>/dev` 读 major:minor
mknod，失败硬退出（字面函数隔离测试 8/8 通过）。不加载/修改宿主内核模块。

## 必备独立缓存：pvrsrvkm.ko（未来源同步不得遗漏）

GPU 内核模块 `pvrsrvkm.ko`（40,238,360 B，vermagic 须与内核一致
`6.6.98-rt58-sun60iw2 SMP preempt_rt`）**不在镜像内核 deb 内**，单独保存在
`/home/zyi/zero3w-build/.tmp/gpu_modules_sun60iw2/pvrsrvkm.ko`，另有备份：
`/home/zyi/.local/state/zcode-build-host/orangepi-build/lanes/zero3w-image/`
（handoff-orin-native-build.md §pvrsrvkm 有精确备份位置与校验）。从本仓库
重新同步 Orin 源树时必须一并恢复该文件，否则镜像缺 GPU 内核模块。

## 容器名预检与安全续建（不要无条件 docker rm -f）

历史成功容器名保留备查：`zero3w-native-build`（run3）、
`zero3w-locale-r2`（双文件 locale 修正版，产出上表终候选）。新开构建：
容器名与独立输出目录由**同一个 TAG 派生**（时间戳+PID），二者任一已存在
即拒绝执行，绝不覆写旧像。完整命令可直接使用（无占位符）：

```bash
ssh zyi@192.168.55.1
# 1) Orin 是 arm64，容器镜像也必须是
uname -m; docker image inspect orangepi:latest --format '{{.Architecture}}'
# 2) 新任务 TAG：NAME 与 OUT 由同一 TAG 派生，且拒绝已存在的目标
TAG="zero3w-$(date +%Y%m%d-%H%M%S)-$$"
NAME="$TAG"; OUT="/home/zyi/$TAG-output"
docker ps -a --filter name="$NAME" --format '{{.Names}} {{.Status}}' | grep -q . && { echo "REFUSE: container $NAME exists"; exit 1; }
[[ -e "$OUT" ]] && { echo "REFUSE: output dir $OUT exists"; exit 1; }
# 3) 独立输出目录（debs 用普通复制 cp -a 预填充，勿硬链接；保留缓存与
#    源树 .tmp/gpu_modules_sun60iw2/pvrsrvkm.ko）
mkdir -p "$OUT"; cp -a /home/zyi/zero3w-build/output/debs "$OUT/"
# 4) 完整启动命令（独立 output bind 到 /root/orangepi/output，
#    不触碰旧镜像目录；最多 4 jobs）
docker run -d --name "$NAME" --privileged \
  -w /root/orangepi -v /home/zyi/zero3w-build:/root/orangepi \
  -v "$OUT":/root/orangepi/output \
  --entrypoint /bin/bash orangepi:latest \
  -c 'git config --global --add safe.directory "*" || true; \
      exec env IGNORE_UPDATES=yes ./build.sh a733-noble-desktop \
      CTHREADS=-j4 CLEAN_LEVEL=oldcache PROGRESS_LOG_TO_FILE=yes'
docker logs -f "$NAME"
```

## 冻结输入与源重建

从本仓库重建 Orin 同步树的精确输入与校验见（注意：`lanes/…` 在托管状态根
`/home/zyi/.local/state/zcode-build-host/orangepi-build/` 下，不在仓库根）：
`lanes/zero3w-image/handoff-orin-native-build.md`（preset sha、白名单 patch、
10 个 deb md5、img-bxm sha、scp.fex 工作副本 sha256、pvrsrvkm 备份位置）
与 `lanes/zero3w-image/handoff-orin-whitelist.patch`（4 文件工作树 diff，
与冻结基线实证等同）。

## 已产出镜像（构建/静态验收层，未上板；候选状态诚实标注）

| 镜像 | 字节 | SHA256 | 状态 |
|---|---|---|---|
| `Orangepizero3w_1.0.2_…img`（locale-r2 终候选，`/home/zyi/zero3w-locale-r2/output/images/`） | 7,696,547,840 | `9c080a66…f15b5` | 双文件修正版构建（容器 `zero3w-locale-r2` Exit0 6min，healer 触发日志在案）；实测 legacy+modern 两文件 `LANG=en_US.UTF-8`、locale.gen 0 坏行、PAM 消费行在位、graphical.target 默认（无 /etc override）、0031 串=1、vermagic `6.6.98-rt58-sun60iw2 SMP preempt_rt`；canonical 16/16、R23 5/5（日志 `/home/zyi/zero3w-locale-r2/acceptance/`） |
| `Orangepizero3w_1.0.2_…img`（run3 旧候选，原样保留） | 7,696,547,840 | `a62d6d9b…9c8c` | Orin 批量只读验收实测：legacy `/etc/default/locale` `LANG=` 为空（PAM 消费者受害）、modern 正确——已被 r2 取代，不作为最终候选 |

语言（locale）事实以对真实候选镜像的两路径实读为准（2026-10-25 批量验收 +
r2 验收）：Zero 旧候选 a62d 为 legacy 空/modern 正确；A7Z 旧候选 38d 为
legacy 正确/modern 空。双文件版由官方 `update-locale --locale-file=…` 显式
写两份并在构建末尾硬断言；r2 两像快验均 rc=0。最终严格验收以独立
final-verification lane 入口为准（其 RESULT.md 见托管状态根
`lanes/final-verification/`）。

## 续接

- 状态/进度：`/home/zyi/.local/state/zcode-build-host/orangepi-build/`
  （`task-state.json`、`progress.md`、`reviews/`）。
- 验收脚本：Orin `/home/zyi/zero3w-build/acceptance/`
  （canonical `check-image-gpu.sh --board zero3w` + R23 locale +
  lane `accept-image.sh`）。

## Ubuntu 官方桌面品牌新像（2026-10-26，当前交付，软件验收全 PASS）

在 locale-r2 之上，本轮把桌面用户可见面替换为 Ubuntu 官方组件（会话/设置/Yaru×4/官方壁纸/Plymouth spinner/MOTD/issue/Epiphany 浏览器），保留 BSP 技术链与账户。源码选择提交：本仓 `7224fe2`（8 文件：makeboarddeb/distributions/customize-image/config-a733-noble-desktop/sun60iw2.conf/gnome postinst/gnome+browsers create_desktop_package）。r2 像原样保留为回退基线。镜像仍是项目 BSP 定制构建，非 Canonical 发行/认证。

复现（Orin AGX arm64，最多 1 大构建；已验事实参数）：

```bash
OUT_BASE=/home/zyi/zero3w-ubfinal-repro-$(date +%Y%m%d-%H%M%S); OUT=$OUT_BASE/output; mkdir -p "$OUT"
sudo cp -a /home/zyi/zero3w-ubuntu-desktop/output/debs/. "$OUT"/debs/
docker run --privileged -w /root/orangepi --entrypoint /bin/bash \
  -v /home/zyi/zero3w-build:/root/orangepi -v "$OUT":/root/orangepi/output orangepi:latest \
  -c 'exec env IGNORE_UPDATES=yes ./build.sh a733-noble-desktop CTHREADS=-j4 CLEAN_LEVEL=oldcache PROGRESS_LOG_TO_FILE=yes'
```

- 必须显式 `--privileged --entrypoint /bin/bash`：镜像默认 ENTRYPOINT `["/bin/bash","/root/orangepi/build.sh"]` 会把 `bash -c` 后参数当构建配置吞掉；无 privileged 容器内无 loop 设备。输出 bind 只套一层（实际 base/output → `/root/orangepi/output`）。`IGNORE_UPDATES=yes` 是 env 前缀，`CTHREADS/CLEAN_LEVEL/PROGRESS_LOG_TO_FILE` 是 build.sh 后命令行覆盖（实测位置）。
- 【历史，已被 8311 新像替代】本轮产物：容器 `zero3w-ubfinal-20261026-005321` Exit 0，`/home/zyi/zero3w-ubuntu-desktop/output/images/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img`，7,952,400,384 B，SHA256 `30e89ed42bd0e6f6e6b2b7268eeaacb2b88eb5a5fb47748743d0890052933cc1`（sidecar `.img.sha` 在位）。rootfs 缓存 `noble-gnome-arm64.ae8892269d247db1947ae6fb937f7eae.tar.lz4`（sha256 `adbe9ff9…dae5a`）同哈希复用；`CLEAN_LEVEL=oldcache` 内核/U-Boot 1.0.2 debs 不清不重编；旧 bsp-cli 在 `output/debs/noble/backup-pre-ubfinal/`。
- 验收（只读，可复制）：
```bash
BOARD=zero3w
IMG=/home/zyi/zero3w-ubuntu-desktop/output/images/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img
SHA=30e89ed42bd0e6f6e6b2b7268eeaacb2b88eb5a5fb47748743d0890052933cc1
BYTES=7952400384
sudo bash /home/zyi/a733-final-acceptance/a733-final-acceptance.sh --board "$BOARD" --expected-sha "$SHA" --expected-bytes "$BYTES" "$IMG"
sudo bash /home/zyi/a733-final-acceptance/ubuntu-desktop-check.sh --board "$BOARD" --expected-sha "$SHA" --expected-bytes "$BYTES" "$IMG"
```
  c750 入口 sha `c750c908…`（实测 PASS 27/27 + GPU 16/16 + locale 5/5）；品牌入口最终 sha `cee2524f…`（实测 PASS 52/52）。完整记录见托管根 `FINAL-DELIVERY.md`。
- 硬件 not_tested：未刷卡未上电；无唯一介质身份与覆盖授权不写盘。

## 上板验收清单（2026-10-26，等唯一介质与上电）

**2026-10-27 更新：已刷卡上板，验收完成。** 卡 = Orin 读卡器 /dev/sdb 29.1G，烧录读回校验一致
（烧录日志经 sshpass+flash-image.sh，卡头备份 `/home/zyi/tina5/sd-backup/sd-head-sdb-20261026-223301.img`）。
验收结果：基础项全过（RT 内核/扩容/3.7G 内存/WiFi/0031 串）；**deep 挂起循环 50/50 通过**
（rc 全 0、WiFi 1–2 s 恢复、0 WARNING；日志 `e902/verify-logs/deep-loop-20261027-014541/`）；
s2idle 回归 rc=0。**注意**：GNOME 镜像上 deep 挂起需先摘 plymouth + 停 gdm3（DE0 显示驱动
IOMMU 风暴打满 journald 导致 freeze 失败；细节与内核 bug 挂账见
`e902/doc/deep-suspend-HANDOFF.md` 2026-10-26/27 节）。未测：按键/USB/GPIO 唤醒。

最终像 `30e89ed4…` 已含 deep 休眠两个修复（内核 deb `6037bd20` 带 0031，启动包 scp.fex =
b51ac23b，源码已提交：2e516bf/11836c8/29377d4），刷卡后按序验收：

1. **基础**：上电串口登录零干预；`uname -r` = `6.6.98-rt58-sun60iw2`；WiFi 连上、ssh 可达。
2. **deep 挂起循环**（镜像验证的核心项）：主机跑
   `BOARD=<ip> N=50 bash e902/tests/board/deep-suspend-loop.sh`
   （`echo deep > /sys/power/mem_sleep` + RTC +15 s 唤醒；判 rc=0、WiFi 网关恢复、无新 WARNING）。
   参考：10-10 在 Tina 镜像 + 手工替换模块上 50/50 通过；镜像上的模块是构建产物，首次跑建议先 `N=5`。
3. **s2idle 回归**：`echo s2idle > /sys/power/mem_sleep` 后同法挂起一次，确认未退化。
4. **deep 源码校验**（可选）：板上 `sudo devmem 0x0709010C`（save_state_flag）挂起后应为 0xf3f3XXXX 流程值；
   `dmesg | grep -i "suspend exit"` 应有 `PM: suspend exit`。
5. **镜像内 0031 生效证据**：挂起循环日志无 `aic8800 cmd timed-out`；`cmd 0x1402 refused` 可出现（无害）。
6. **尚未测过的唤醒源**：按键（PL3 PWR）、USB、GPIO 唤醒——测到再记。

烧写用 Orin 上的 `flash-image.sh` 流程或本仓 `tina-zero3w/flash-image.sh`；无唯一介质身份与覆盖授权仍不写盘。

## P1 pvrsrvkm 显示修复（2026-10-27，全部时间真实 UTC；session zero3w-zcode-exec e4a4284b）

### 背景
板上 6.6.98-rt58-sun60iw2 的厂商 GPU 模块 pvrsrvkm 存在 dmabuf exporter 契约缺陷
（MapCommon 手填 raw 物理 SG 无 DMA map、UnmapCommon 却 dma_unmap_sg、跨 attach 共享表），
实证为 DE0 IOMMU 故障风暴（~120/s）与 GNOME 楔死根因（HW/display-diagnosis/61-66 号证据）。
P1 rev8 修复：CPU 页 SG + PhysHeap 转换 + 每 attach 独立表 + dma_map_sgtable/
dma_unmap_sgtable 正规配对 + PMR pin 1:1 + 全失败路径清理。Codex 批准链：
display-diagnosis/CODEX-APPROVED.txt（15:12Z 编译+方案）→ lanes/zero3w-zcode-exec/
CODEX-DEPLOY-APPROVED.txt（15:42:30Z 部署+7 条必改）→ 已执行。

### 源补丁
- **userpatches/kernel/sun60iw2-current/0033-pvrsrvkm-dmabuf-sgtable-dma-pairing.patch**
  sha256 = 7be62d4f2922016003927bd8fa9fd43493fa5e8312e047cfc3ddede6d423880b
  内容 = candidate-p1 rev8 + 已批准的未用标签 OkUnlock 删除（最终态单文件 diff，237 行）。
  本地 git 提交 **39b90ae**（另含 AGENTS.md 模型入口句更新）。
- 目标文件（**真实编译变体 = img-bxm**，勿取 img-rgx）：
  `bsp/modules/gpu/img-bxm/linux/rogue_km/services/server/env/linux/physmem_dmabuf.c`
  img-rgx/linux（405ecd3e）与 android（0afe1efe）变体未补丁未编译，保持原样。
- 复现闭环（已实测）：pristine 源 sha c85fafd871e5… + 0033 补丁 `patch -p1 -N`
  （dry-run clean）→ 应用后 sha **e4326d7876f91611…** == Orin 生产树被编译文件
  == 容器 kbuild staging 副本。pristine 副本留存于构建容器 /tmp/physmem_dmabuf.c.pre-p1
  （docker cp 中转 Orin /tmp/pre-p1.c）。

### 构建环境（Orin AGX，2026-10-27 15:0x–15:2x UTC 实录）
- host zyi@192.168.55.1，容器 **zero3w-gpu-fix**（orangepi:latest，gcc **11.4.0**，
  -j4 上限），生产树 /home/zyi/zero3w-build/kernel/orange-pi-6.6-sun60iw2（挂载 /root/orangepi）。
- 树前置（原为缺 RT 的 pristine 快照）：按 compilation.sh:1022 语义平铺应用
  userpatches/kernel/sun60iw2-current/ 26 个补丁（0000-rt58..0032，experimental/ 不自动应用），
  以 headers deb 的权威 .config（md5 8eef6443…，CONFIG_PREEMPT_RT=y）olddefconfig，
  Module.symvers 取自本地权威树 Oct25 17:42 构建态（13838 行，与 headers deb 同行数），
  make LOCALVERSION=-sun60iw2 prepare modules_prepare → UTS_RELEASE 精确
  "6.6.98-rt58-sun60iw2"（无 "+"）。详见 zero3w-hardware/focused-exec/GPU-BUILD-CHECKPOINT.md。
- 模块构建命令（容器内，语义同 compilation.sh:532）：
  `make -C bsp/modules/gpu LICHEE_TOOLCHAIN_PATH=/usr/bin/ LICHEE_CROSS_COMPILER= LICHEE_PLATFORM=linux LICHEE_KERN_DIR=/root/orangepi/kernel/orange-pi-6.6-sun60iw2 ARCH=arm64 LOCALVERSION=-sun60iw2 -j4`
  rc 文件：基线 /tmp/gpu-build3.rc=0、P1 /tmp/gpu-p1b.rc=0（真实 rc）。
- 产物：/tmp/pvrsrvkm-p1.ko 40,227,072B sha **192ec1c1359369ca6d6c54bd2c0016de6588027d636ba76b82a1f175fb2be90b**
  （vermagic 6.6.98-rt58-sun60iw2 SMP preempt_rt mod_unload aarch64；新增外部符号仅
  dma_map_sgtable、mem_section，其余 317 与旧全同；GNU build-id 5c06f76f7cd542018274a3eda748cde05e82a684）。
  本地归档 HW/evidence/assets/gpu-fix/pvrsrvkm-p1-192ec1c1.ko（同 hash）。

### 持久复现 bundle
- 不可变归档：`zero3w-hardware/evidence/assets/gpu-fix/repro-bundle.tar.gz`
  sha256 = 29f35174713448177893b014b2398704825b9e3a3f03322e1bd0033d5a4b2d93
  （内含权威 .config sha d18d9b85 [CONFIG_PREEMPT_RT=y]、Module.symvers sha a16912d3 [13838 行]、
  真实 rc 文件 gpu-build3.rc=0 / gpu-p1b.rc=0、容器镜像 sha256:ad1f0186…、gcc 版本；
  26 个 build-time userpatch sha 清单见 zero3w-hardware/evidence/78-repro-bundle-manifest.txt）。
  不再只依赖 /tmp 或可变 orangepi:latest 标签。

### 缓存与部署
- 缓存 .tmp/gpu_modules_sun60iw2/：pvrsrvkm.ko 已更新为 P1（192ec1c1），原件保留为
  pvrsrvkm.ko.orig-d85b3564（d85b3564f94ecf…），MANIFEST.txt 记全链（16:33Z）。
- 部署（板，普通文件三步+验证，全部批准程序）：唯一备份 /root/pvrsrvkm-deploy-backup-
  20261027T154326Z（旧 ko+13 个 modules.*+systemd/GDM 配置+ROLLBACK.sh）→ 同 fs 临时
  hash → atomic rename → depmod rc0 → 受控 multi-user boot → modprobe → **sysfs
  .note.gnu.build-id 解码 == 5c06f76f…（主判据）**。出厂 ko 无 srcversion，vermagic/文件
  hash 不作身份证明。
- 实机结果：DE0(3900000.iommu) 故障 IRQ 自 P1 boot 起 0（旧 driver ~120/s、39min 累计
  368164）；默认 graphical 正常 reboot ~39s 自动起会话；clpeak rc0 逐项与基线一致
  （float2 62.24/62.25 等）；GUI 态 RTC20s s2idle 真实进出（wakeup IRQ65）；
  注意早期 50/50 通过是**旧镜像+停 GDM** 的特定条件，与本轮 GUI-only s2idle
  是不同条件下的记录，不互相覆盖；PowerVR GBM
  GLES probe（a581bdb2）rc0 32 帧毒化 readback 全过。证据 zero3w-hardware/evidence/74-*,76-*。
- native Wayland 客户端（glmark2/eglgears rc139）候选**已被实际证据拒绝并关闭**：
  M1/M2 探针证实 vendor libEGL 客户端扩展无 platform_wayland、显式请求返回
  EGL_BAD_PARAMETER（evidence 78-egl-platform-m1m2）；Zink 25.0.7 运行时失败
  （vendor Vulkan geometryShader=false）；GCM 16B 契约探针等材料存
  lanes/zero3w-zcode-gpu-probe/probe/（EGL-PLATFORM-REVIEW.md /
  ZINK-*.md / DIAGNOSTIC-*.md）。无可用兼容路线承诺；如需继续走厂商 SDK/新
  ICD 前提，见 WAYLAND-COMPATIBILITY-PLAN §6 F1–F6。

### 旧镜像保留
最终已交付镜像 **不覆盖**：
`/home/zyi/zero3w-ubuntu-desktop/output/images/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98/…img`
7,952,400,384B sha 30e89ed42bd0e6f6e6b2b7268eeaacb2b88eb5a5fb47748743d0890052933cc1
（内含旧 pvrsrvkm d85b3564 与旧 boot BMP；P1 修复与品牌 BMP 需下一次组装才进新镜像）。
新镜像组装**已完成**（8311de66…，见顶部"当前权威状态"）；原 30e89 像目录已
整体改名 `…_old-30e89ed4/`（img basename 不变）。

## RC-ce3 软件交付（执行区间 2026-10-28T03:46–12:32Z 真实 UTC；板暂停期纯软件，未刷板；产物文件名时间戳仅为标识）

- **推荐产物**（Orin `/home/zyi/rc-delivery-20261028T0400Z/`；manifest `SHA256SUMS-DELIVERY.txt`
  fullSHA `12e84f498a2583fa4a2020126f39fa20778e464803fe8d138fd159551bd6b847`，35 条，小文件 sha256 -c rc=0）：
  - Zero RC `images/Orangepizero3w-RC-ce3/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img`
    = `bdf4a2b7849ee7794ed500fae17d5db90045510fc3490326421b5329bcf32aa2`（7,990,149,120 B）
  - A7Z RC `images/Cubiea7z-RC-ce3/Cubiea7z_1.0.1_ubuntu_noble_desktop_gnome_linux6.6.98.img`
    = `74255c3bd41e747ea7ee0f950d7372fe7732ecd163397752af3e344757cf6727`
  - kernel deb：`kernel-debs/linux-image-current-sun60iw2_1.0.2+ce3_arm64.deb`=`2d5f9602dd55163ebb058ecb1ffccafc904cd9d4a6b5a2bd5ed0fcd405d33465`；
    `…1.0.1+ce3_arm64.deb`=`c22902c5b01af7af41025b1603a3ae04fefbbf8812bbabf56c89ab0779f20025`
  - uImage：`kernel-debs/uImage-zero-1.0.2+ce3`=`0497f3180c16bdec130cdd16caeb5e8cc01f07de997b56180fc806ada4fe0535`；
    `uImage-a7z-1.0.1+ce3`=`749675578a748e03cfdb0a59d7d30729d0669bd9fa268387327a79823eae8cc8`
  - 私有 Mesa deb `a733-mesa2507_25.0.7-r3_arm64.deb`=`1c6b727af433287919b886ef61f7c531dc7f3e6108893f3e8ea6abc16a9e6d49`
  - NPU shim 推荐 **v3** `cvabi-shim-pkg-v3-20261028T1235Z.tar.gz`=`369061d9638b8c2beedc9ed945b9a84e8d0dce539f28944acf11535dc11863c2`
    （v1 fb7a43b5 WITHDRAWN；v2 bfbdd061 SUPERSEDED；说明文件在交付目录）

### 源码位置与 Orin 工具（真实路径，hash 实核一致）
- 本机权威仓 commit：orangepi-build `6bccb19`（docs+closure；前序 7e7b10f）、a7z-build `424ffac`。
- Orin 持久工具目录 `/home/zyi/zero3w-build/scripts/rc/`（非 /tmp）：
  `finalize-rc-image.sh`=`f1cfb511f3981e315f993845e8b872db3945f9cfa592f737c7c8e656e0768cf1`、
  `qa-rc-image.sh`=`60ff0b0c34f36904d277d00d80c42f2df606a85d292d7623012e76619945d914`、
  `make-kernel-ce-deb.sh`=`833cb6bd67175d54379f92dcdb6bbb60163e96bfdf00793e54fb3a81aeb7a949`、
  `make-a733-mesa2507-deb.sh`（packager）=`bed732d994598652184c255ad129dc500af0fbb30b115d1fa6fb85d84a26772b`。
  **2026-10-28 晚更新（源码轮，含 Codex-NPU-REVIEW-1/2 修正，待复审）**：
  `finalize-rc-image.sh` LAUNCH_SHA 现行值 = yolo-launch.sh v2.2
  `e691e95a47219d3f06c091535fbdb2076693a15418dede5963ab002c0e8e7350`
  （普通用户私有 workspace + rc0 无输出/非普通文件拒绝 rc65 + vendor 相对参数
  优先 + 相对 YOLO_OUT_DIR 预先绝对化；详见
  ar0234-port/tools/hwtest/npu-nbg-runner/README.md 与
  test-yolo-launch-fixture.sh host 回归 20/20 PASS rc0）。中间版 f1fae15f…/17f87e49… 与 v1 63a39a7… 均为历史记录，不用于任何新校验。vendor/OpenCV/shim
  三 pin 未动。旧 cvabi-shim-pkg-v3 tar（369061d9…，内含 v1 launcher）对新
  finalizer 故意 fail-closed；需 Orin 重打 v4 包（cvabi_wrap.so 仅在 Orin）并
  真板验证后才算交付。
- 路径映射（真实 docker mount）：镜像组装容器 `-v /home/zyi/zero3w-build:/root/orangepi` +
  `-v $OUT:/root/orangepi/output`（A7Z 同构换 `/home/zyi/a7z-build`）；kernel 编译容器
  `-v /home/zyi/zero3w-build:/root/orangepi`（zero3w-gpu-fix）/ `-v /home/zyi/a7z-build:/root/orangepi`（a7z-kernel-r3）；
  QA 在特权容器 ro bind 镜像目录 + rw /qaout；finalizer 在特权容器 **rw bind 镜像目录**执行。
  缓存：rootfs `noble-gnome-arm64.ae889226….tar.lz4` 复用；Zero kernel 源态=冻结 v3+peer-v2+0009（.tmp/ce-gcm-off-…）；
  A7Z=a7z-build 树补齐 0035-0038 后重建（.tmp/a7z-ce-r3-…，build-id 9dc3142c…）。

### 只读 QA（完整可复制命令；**勿在已交付镜像上实际重跑**——以下为留档复现模板）
QA 需 8 个实参且全为 FULL SHA/精确路径；容器内工具路径=/root/orangepi/scripts/rc（bind 源
/home/zyi/zero3w-build）。两例均以已交付镜像 ro bind + 期望值（取自 qa-strict2 日志与 state）构成：

Zero（镜像 bdf4a2b7849ee7794ed500fae17d5db90045510fc3490326421b5329bcf32aa2；kernel
66d30e8d9bdce7334bb97072918fbff1ad43c9d2863e174a19b89ed7ca25a2c6；config
d18d9b8516c67516759f150efa2bb2b1ac9ccd25f7c888f3399e89b7f5cfc034；P1
192ec1c1359369ca6d6c54bd2c0016de6588027d636ba76b82a1f175fb2be90b）：
```
docker run --rm -it --privileged --entrypoint /bin/bash   -v /home/zyi/zero3w-build:/root/orangepi:ro   -v /home/zyi/rc-delivery-20261028T0400Z/images/Orangepizero3w-RC-ce3:/imgz:ro   -v /home/zyi/rc-delivery-20261028T0400Z/kernel-debs:/debs:ro   orangepi:latest -c 'apt-get update -qq >/dev/null && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq device-tree-compiler python3 binutils >/dev/null 2>&1; bash /root/orangepi/scripts/rc/qa-rc-image.sh zero /imgz/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img bdf4a2b7849ee7794ed500fae17d5db90045510fc3490326421b5329bcf32aa2 66d30e8d9bdce7334bb97072918fbff1ad43c9d2863e174a19b89ed7ca25a2c6 d18d9b8516c67516759f150efa2bb2b1ac9ccd25f7c888f3399e89b7f5cfc034 192ec1c1359369ca6d6c54bd2c0016de6588027d636ba76b82a1f175fb2be90b /debs/linux-image-current-sun60iw2_1.0.2+ce3_arm64.deb /root/orangepi/scripts/rc/make-a733-mesa2507-deb.sh'
```
A7Z（镜像 74255c3bd41e747ea7ee0f950d7372fe7732ecd163397752af3e344757cf6727；kernel
1b8f16b468289769e00d604821cc1b246ef43f36171dacfe23506f010a788be3；config
ff930a569f8d3bf24bfc74e5a666bc91280d72ab2445e8ae49d02020506cc01a；P1
071e1ef7f6ab11dadffe7837367470687f44ff77cf1f68630202dd2b00a40f9b）：
```
docker run --rm -it --privileged --entrypoint /bin/bash   -v /home/zyi/zero3w-build:/root/orangepi:ro   -v /home/zyi/rc-delivery-20261028T0400Z/images/Cubiea7z-RC-ce3:/imga:ro   -v /home/zyi/rc-delivery-20261028T0400Z/kernel-debs:/debs:ro   orangepi:latest -c 'apt-get update -qq >/dev/null && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq device-tree-compiler python3 binutils >/dev/null 2>&1; bash /root/orangepi/scripts/rc/qa-rc-image.sh a7z /imga/Cubiea7z_1.0.1_ubuntu_noble_desktop_gnome_linux6.6.98.img 74255c3bd41e747ea7ee0f950d7372fe7732ecd163397752af3e344757cf6727 1b8f16b468289769e00d604821cc1b246ef43f36171dacfe23506f010a788be3 ff930a569f8d3bf24bfc74e5a666bc91280d72ab2445e8ae49d02020506cc01a 071e1ef7f6ab11dadffe7837367470687f44ff77cf1f68630202dd2b00a40f9b /debs/linux-image-current-sun60iw2_1.0.1+ce3_arm64.deb /root/orangepi/scripts/rc/make-a733-mesa2507-deb.sh'
```
（历史实测输出=qa-strict2-zero.log 51 OK / qa-strict2-a7z.log 45 OK，rc=0。）

### kernel deb 重打包与镜像组装（同前节要点，命令入口）
- kernel deb：`bash /root/orangepi/scripts/rc/make-kernel-ce-deb.sh <old.deb> <ver> <Image> <System.map> <.config> <outdir>`
  Zero 输入：old=/root/orangepi/output/debs/linux-image-current-sun60iw2_1.0.2_arm64.deb，
  Image/System.map=/root/orangepi/.tmp/ce-gcm-off-20261028T032816Z/artifacts/ 下同名文件，config=树 .config，
  ver=1.0.2+ce3；A7Z：old=1.0.1、artifacts=/root/orangepi/.tmp/a7z-ce-r3-20261028T035614Z/artifacts/、ver=1.0.1+ce3。
- 镜像组装（既有缓存流程，OUT 全新目录，见上文 env）→ 组装后对**该次新 OUT 产物**执行 finalize（下）。

### finalize（shim 装入）——仅用于**未来新构建 OUT 目录**的新镜像
- 边界：只对当次组装产出的新 .img 使用；**绝不**对已交付/已接受镜像重做后处理（重跑会在镜像内追加
  新的 backup 目录、改变 hash；旧交付 SHA 也不构成未来重新组装产物必相同的承诺——每次组装后必须重算）。
- 模板（工具 ro bind 到 /root/orangepi/scripts/rc；新输出 imgdir **rw** bind；extras ro bind；新输出须已存在）：
```
docker run --rm -it --privileged --entrypoint /bin/bash   -v /home/zyi/zero3w-build:/root/orangepi:ro   -v /home/zyi/<NEW-TAG>-output/images/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98:/imgdir:rw   -v /home/zyi/zero3w-build/rc-extra-debs:/extras:ro   orangepi:latest -c 'bash /root/orangepi/scripts/rc/finalize-rc-image.sh /imgdir/Orangepizero3w_1.0.2_ubuntu_noble_desktop_gnome_linux6.6.98.img /extras/cvabi-shim-pkg-v3-20261028T1235Z.tar.gz'
```
（A7Z 同构：源 bind 换 /home/zyi/a7z-build，extras 换 /home/zyi/a7z-build/rc-extra-debs，imgdir 换
Cubiea7z_1.0.1_… 目录。脚本自身做 MBR 验证→ro pins→成员白名单→manifest/pins→rw 装入自有文件→清
staging→sidecar 重算；负控 F1-F4 已测。）

- 旧 62 项 QA（qa/qa-rc3.log）保留为**历史**，范围有限（无全镜像 SHA、DTB glob 误中 .orig、相机/依赖/GLVND-md5 缺项）；
  权威=qa-strict2-*.log。相机证据为静态 DT/dpkg/服务条件（Zero），不称 sensor 运行。
- 硬件边界：**新 CE 内核与新 RC 镜像未上板未验收**（板仍待外部断电上电；上板/刷写需另行批准）；
  历史 BT/YOLO/Wayland R3 板测记录仍有效（evidence 125/126 等，均为旧内核/旧镜像条件）。
