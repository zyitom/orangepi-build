# 深度只读审查报告 v3 — 0044 MMC / 0005 DRDY / drdy-ring（2026-10-30）

> **v3 修订说明（最终）**：
> 1. 快照限定：0044 在**本审查启动快照**时为未跟踪文件；现已由原 zcode 以
>    **c07969f** 提交并部署（acl5 内核 build #10）。候选补丁仍全部
>    **NOT APPLIED**，A2 仍**开放**。
> 2. B3 读端候选的顺序修正：显式两道读屏障
>    （w1 读取后、entry load 后各一道），aarch64 用保守全系统 `dmb sy`
>    （不假定 GCC acquire 降级的 dmb ishld/inner-shareable 覆盖 E902 域）；
>    撤回 v2 "Device/Normal 映射均成立"的表述——弱序 Normal 映射下若无第一道
>    屏障可"读旧 entry + 两次 widx 同新值"造成误接受。已用候选临时 apply +
>    x86/aarch64 双 syntax gate + 宿主逻辑 harness（逐语句同构）验证；仍
>    **未在 ARM64/RV32 实板验证**。u32 widx 环回不支持边界不变。
> 3. C2/C3/C4 撤回"缓存 DTS 未启用 = 无法测试"的推断：按 13ae6f8 的
>    `e902/verify-logs/lane2-20261029T1757Z/`（实板、acl5 内核 #10）——
>    UART2/SPI3 **已启用**，11↔13 回环 3/3 PASS、PB0↔PB1 GPIO 双向 PASS、
>    PE2↔PE3（19↔21）双向 GPIO PASS + SPI3 1MHz 全双工回显、
>    PE1↔PE3（23↔21）未观测连通（浮空）。只能说实测连线与 **19↔21** 相符；
>    用户所述 21↔23 未被硬件证实，物理位置须人工核对。不要求改 DTS/dtbo。
> 4. C1/W1：PL4=pin28、PL5=pin27 已由官方手册证据
>    `e902/doc/e902/PINOUT-40PIN-ZERO3W.md`（用户手册 v1.0 §3.14，40/40 全表）
>    证实；dts 中被注释的 gpio-line-names 非权威，撤回据此降级官方映射的表述。
>    DRDY 缺实板验证是独立事项，不影响映射证据。
> 5. B9 补强：lane2 正式 SCP 只读复核（boot e864bd4a，镜像 b51ac23b）报告
>    **DRDY NOT_DEPLOYED** —— 当前板上 SCP 未含 0005，全链路实板验证完全未开始。

> **v2 修订说明**（保留）：v1 报告中的两处结论按主 Codex 审阅意见撤回/降级，v1 实验与
> 原始日志保留在 `tests/logs/`（`ring-wrap-test-v1-FLAWED.c`、`v1-run-pre-fix.log`）：
> 1. v1 宿主机实验的 "156 torn" 不可信：编码使 hi 半在 n_edges=4000 内恒为 0，
>    且 m=1..8 的识别窗把超过 8 圈的完全有效新值错标为 torn。v2 用双射编码 +
>    全范围 oracle 重跑：**0 torn（机会性）**，确定可复现的是**错标**（回绕覆写）。
>    "撕裂"改由**确定性强制交织**实验证明"协议允许"，不声称测得任何硬件概率。
> 2. MMC 候选补丁降级为**诊断草案**：超时路径未闭合 unmap 风险，不宣称安全修复/
>    可生产；适用基线 = 0044 之前的 vendor 源，不可原位替换已部署的 0044。
> 3. 读端候选改为与宿主机 harness 完全同构的 volatile+acquire-fence 读法
>    （v1 harness 用 C11 atomic，与原文件 volatile 语义不等价），并显式声明
>    x86 宿主不能验证 ARM64/RV32 内存序、u32 widx 环回未做模运算处理（fail-closed）。

审查者：zcode 只读审计代理。
范围：未跟踪的
`userpatches/kernel/sun60iw2-current/0044-sunxi-mmc-remove-dead-idmac-own-wait.patch`、
`e902/vendor-scp/patches/0005-drdy-timestamp-service.patch`、
`e902/tests/board/drdy-ring.c`，对照缓存源码
`kernel/orange-pi-6.6-sun60iw2`（含 verify-logs）与 `e902/vendor-ref/arisc`
（含 scp.map、已编译 drdy.o、build.sh）。

**约束遵守**：未修改任何被审计/被 zcode 会话使用的原文件；未碰串口、SSH、构建、
刷写、git 状态；未与 Zero3W GPIO helper / A7Z CE helper 争用。候选补丁标注
**CANDIDATE, NOT APPLIED** 及适用基线。

标注约定：**[事实]** = 源码/产物/实验直接证明；**[推断]** = 逻辑成立但需板上或
TRM/文档验证；**[宿主实验]** = x86_64 上验证逻辑/谓词，不证明跨 ISA 内存序。

---

## A. MMC 补丁 0044（sunxi-mmc.c 删除 IDMAC OWN 等待）

### A1 [事实，限定为本轮所审日志] 补丁的根因叙述与本轮证据不符：所审日志显示的触发是恢复后 SDIO 重调谐

本轮审查的 verify-logs/continue-20261030T0000Z/ 各 dmesg 中，每条
`wait dma hold bit clear timeout` 紧跟 `start tuning, tuning clk = 200000000
opcode=19`（4021000 = SDIO WiFi，speed mode 6 = SDR104），出现在每次 resume 后
的重调谐阶段。机理（源码证明）：

- `sunxi_mmc_execute_tuning()` 调谐期间**临时清除** `SUNXI_SC_EN_RETRY`
  （sunxi-mmc.c:2484-2487，2623-2625 恢复）；
- 每个失败的 CMD19 在 `sunxi_mmc_finalize_request()` 走无重试分支
  （mrq_retry == NULL，sunxi-mmc.c:1088-1091），从而**会**执行
  `sunxi_mmc_wait_dma_done()`（sunxi-mmc.c:1181-1182）；
- 该等待在 hardirq 上下文执行（`sunxi_mmc_irq` → finalize，sunxi-mmc.c:1349，
  持 `spin_lock(&host->lock)`），超时 = 20000 次迭代 + 后半程 10000 次
  `udelay(1)` ≈ 10 ms+，每个失败相位一次，日志显示每次 resume 3-4 次。

补丁删除该等待确实消除这个 hardirq 长自旋（收益成立），但提交说明必须改写，
否则回归判定会找错场景。**限定**：这只是本轮所审日志显示的触发证据，
不据此断言它是所有可能超时场景的唯一根因（其他 abort 路径同样执行该等待）。

### A2 [事实] "已安全 unmap" 未被源码证明：finalize 的复位写没有轮询完成位（**未闭合，生产阻塞**）

finalize 数据路径（sunxi-mmc.c:1170-1188）依次写
`REG_DMAC = SDXC_IDMAC_SOFT_RESET`（1173）、`GCTRL |= DMA_RESET`（1176）、
`GCTRL |= FIFO_RESET`（1180），**全部无完成轮询**，随即 `dma_unmap_sg`（1184）。
对照证据：

- 驱动自己的 helper `reset_dmaif/reset_dmactl/reset_fifo`（652-699）均以
  `mmc_wbclr(...,250)` 轮询位清零；
- `start_dma()` 原子路径把"复位位仍置位"当作失败（938-948）——vendor 语义 =
  复位位自清、置位即"复位进行中"；
- 正常完成路径（DDONE 后 OWN 已清）等待本来就瞬时通过，删除对正常路径无影响
  （补丁此点成立）；异常/调谐失败路径上，删除使 unmap 与"IDMAC 可能仍在访存"
  之间只剩亚微秒级余量，而被删等待原本提供 ~10 ms 事实延时。

**不可从源码证明的部分**：复位位清零是否等价于总线 master 完全停止访存——这是
TRM 问题，本树无证据。因此不能把"复位位是唯一可靠指示"写成事实（v1 报告此处
措辞过强，已修正）。

补充 [事实]：`mrq_retry != NULL` 重试路径**原本就**跳过 OWN 等待并照样 unmap
（1181 条件，vendor 既有隐患），随后由 bottom-half 的 `clk_gating_reset()`
（时钟门控硬复位）+ `start_dma()` **带轮询**复位兜底（1642-1746、932-934）；
非重试 abort 路径没有等价兜底。

### A3 [事实，低] 删除后 `host->des_cnt` 只写不读（807 唯一赋值、833 唯一使用）。

### A4 [候选 = 诊断草案，不闭合 A2]

`candidates/mmc-idmac-reset-poll-DIAGNOSTIC.patch`（**NOT APPLIED**，
适用基线 = **0044 之前的 vendor 源**，不适用于 acl5 post-0044 树，
**禁止原位替换已部署 0044**）：

- 删除 OWN 轮询（同 0044），新增 `sunxi_mmc_wait_idmac_reset()`：
  有界自旋（20000 次 readl，无 udelay/睡眠，hardirq 安全）轮询复位位清零，
  超时**只打印**真实语义的 ERR；
- **明确的限制（写入补丁头与代码注释）**：超时路径不改变 unmap 流程，
  "未停 DMA 即 unmap"的 A2 风险**没有被本候选闭合**；生产修复需要设计
  超时恢复路径（例如：保持 mapping 并在缓冲交还上层前执行控制器级恢复如
  `sunxi_mmc_clk_gating_reset()`；注意 finalize 在持锁 hardirq 内，
  不能直接调用现行 clk_gating_reset——它自取 host->lock）。该路径**有意不
  在本候选中发明**，也不采用粗暴 return（会造成 request/lock/映射泄漏）。
- 价值：消除 3-4 次/resume 的 10 ms hardirq 自旋与假日志（不再轮询复位后
  永不清的 OWN 位），日志语义真实化；同时覆盖重试路径既有的零等待 unmap
  （仅增加有界轮询延时，不改流程）。

**结论**：0044 的删除对正常路径安全、对 abort 路径属"风险窗口从 ~10ms 缩至
~µs、未证实安全"；A2 在有 TRM 证据或完整超时恢复设计之前保持**开放/阻塞**。

---

## B. DRDY SCP 补丁 0005 + Linux 读端 drdy-ring.c

### B1 [事实] 读端"单次 64 位 load 原子"注释错误：写端是两次 32 位 store

build.sh:51 `-march=rv32emc -mabi=ilp32e`（RV32 无 64 位 store）；
drdy.o 反汇编（ISR 内）：`sw lo; sw hi; fence rw,rw; sw widx`。
fence+发布保证"见新 widx ⇒ 该条目两半已可见"，但不保证 ARM 侧 64 位 load
在写端两半 store 之间不撕裂（槽位被回绕重写时必须考虑，见 B2）。

### B2 [事实，v2 宿主实验] cmd_dump 一次性快照 widx、无覆写校验：回绕覆写**错标**确定复现

`tests/ring-wrap-test2.c`（全范围 oracle：值 = seq 的双射混合，
`unmix(v)` 唯一定序号，无任何窗口截断）：

- 机会性撕裂 0 例（v1 的 "156 torn" 系分类伪影，见 v2 修订说明）；
- **错标 198/200**：读端逐行慢打印（模拟串口 console dump）时，写端回绕把
  槽位用新边覆写，读端把"完全有效的新边值"标成旧序号 —— 这与内存模型强弱
  无关，是发布协议边界条件，确定复现；
- **撕裂 = 协议允许**：`test 2` 用确定性强制交织（写端停在两半 store 之间、
  读端恰在此刻读）得到从未被任何一端完整写过的值（解码序号 = 无效随机值）。
  这证明协议许可，**不构成**硬件概率测量。

### B3 [候选 = 已校验读法，宿主已验逻辑，板上未验]

`candidates/drdy-ring-candidate-validated-read.patch`（**NOT APPLIED**，
适用于当前树中的 drdy-ring.c；语法检查通过）：

- `drdy_read_entry(h,k,&out)`（v3 顺序）：`w1 = *wp`（volatile）→
  **读屏障 #1** → 谓词 `k < w1 && w1 - k < n_entries` → volatile 读条目 →
  **读屏障 #2** → 复查 widx 不变才接受，100 次重试后报 `<unstable>`；
- **ordering 说明（v3 修正，补丁内）**：显式屏障使顺序不依赖映射属性与编译器
  默认。若无屏障 #1，弱序（如 Normal）映射下 entry load 可被提前满足为
  **旧值**，而 w1/w2 同为新 widx → **误接受**（v2 版本只有屏障 #2，此缺口已
  闭合）；屏障 #2 防"正在覆写的槽"通过复查。aarch64 采用保守**全系统
  `dmb sy`**：CPUX 集群与 E902 在 SRAM A2 上的 shareability/monitor 域关系
  本树无文档，不假定 GCC acquire fence 降级的 `dmb ishld`（inner-shareable）
  能覆盖 E902 域；拿到证据前不缩窄（如 outer-shareable）。非 aarch64 宿主
  （x86 harness）用显式 compiler+CPU fence，仅作逻辑验证。
  **它不是标准 seqlock**（写端无 odd/even 序列），是"发布 + 覆写窗"校验；
- **验证（v3）**：候选已临时 apply 于 /tmp 副本，x86 宿主 gcc 与
  aarch64 交叉 gcc（toolchains/gcc-arm-11.2，dmb sy 分支）双 syntax gate
  通过；`ring-wrap-test2.c::cand_read_entry` 与候选逐语句同构（#else 分支
  seq_cst fence），热环 0 错收、冷静环 0 误拒；**仍未在 ARM64/RV32 实板
  验证**，u32 widx 环回/暖重启 fail-closed、不支持边界不变（见 B3 末尾
  限制清单，未变）；
- **显式限制（补丁内注明，不变）**：(a) x86 宿主只验证谓词逻辑，**不能**验证
  ARM64 读端对 RV32 写端 `fence rw,rw` 的内存序正确性——板上验证仍必需；
  (b) widx 为 u32，**未做模运算比较**：2^32 边（1.6 kHz 下约 31 天）后或
  E902 暖重启（clean_bss 清 widx）后 `k < w1` 失败 → fail-closed 报
  `<unstable>`（不产生错数据），需重新 dump 重定基线；此为已声明的不支持项；
  (c) 拒绝率取决于读写速率比：热环上慢速 dump 会大量报 `<unstable>`，
  这是正确行为（数据确实在被覆写）。

### B4 [事实，宿主压力实验] read_counter()/ISR 的 lo-hi-lo2 撕裂读逻辑正确（初步线索被推翻）

`tests/counter-wrap-test.c`：单 64 位真值计数器 + 每次寄存器访问注入
1-20000 计数推进（模拟慢 MMIO），~1060 万次调用、重试路径 3139 次、
**0 未来值、0 丢回绕**。返回不晚于 hi 读取时刻的一致历史值；
"lo 近顶 + 新 hi"的未来值组合在单次回绕下必然触发重试（数学上不可达）。
ISR 内同一实现（反汇编确认）。同样注明：x86 宿主验证逻辑，非 ARM64/RV32 内存序证明。

### B5 [事实，已验证无误] 中断框架与并发

- CLIC trap 不重开 MIE（crt0.S:172 → e907_com.c:3647 → `interrupt_entry`），
  ISR 不可自嵌套 ⇒ `widx++` RMW 无自竞争；
- 同一 handler 挂 25/26 安全（第二条线进入时 STAT 已 w1c，直接返回）；
- `install_isr`（intc_manager.c:127）覆盖前无其他使用者（gpio_powerkey 仅
  软定时器轮询 + CPUS_IRQ_MAPTO_CPUX，不装 ISR）——补丁叙述属实。

### B6 [事实，需板上测量 = 生产阻塞] PL bank 共享线与 w1c 归属

`drdy_init()` 启动即 `interrupt_enable` CLIC 25/26（drdy.c:143-144），早于
Linux arm；ISR 只检查/w1c 自己的 bit4。husb311/fusb302 PL9 =
`interrupts = <PL 9 IRQ_TYPE_LEVEL_LOW>`（board dts:2584）：

- PL9 触发 → bank 线有效 → E902 进入 ISR → 非本 pin → 直接返回 →
  Linux 清 PL9 pending 前反复重入（E902 侧中断风暴，时长取决于 Linux 处理）；
- **GIC 侧是否仍同时收到该线（fusb302 是否正常）无法从本树判断**——
  补丁自己也标 "to be measured"。未测前 DRDY 不能投产；
- 次级 [事实]：`PL_EINT_CTL`（0x07025210）存在三个无跨核锁的 RMW 写者
  （内核 pinctrl、读端 /dev/mem、SCP standby 路径），极端情形互相丢更新
  （如 PL9 使能丢失）。窗口窄（standby 边界/自检运行期），记录在案。

### B7 [事实，已验证无误] 地址/引脚归属/环布局

- `PIN_REG_PULL(1,i)=R_PIO+0x24`（i<16）、`INT_CTL=+0x210`、`INT_STAT=+0x214`
  （platform_regs.h:358/367/368）＝读端常量 ✓；eint mux 0xe 与内核
  `SUNXI_FUNCTION_IRQ_BANK(0xe,...)` ✓；上升沿=0x0（pin.h:83）✓；
  INTC 25/26（irqnum_config.h:34-35）✓；`PIN_GRP_PL=1` ✓；TS 0x08010000 ✓；
- PL4 无 Linux 属主：`&s_irrx`（dts:3344）与 `&s_pwm0_2`（dts:1518）均
  `status="disabled"` ⇒ 自检拨 pull 不与内核驱动争 PL4 ✓；
- drdy_ring @ E902 0x40021b80（scp.map:1474，0x820=2080B）→ ARM 0x61B80，
  落在读端扫描窗 0x40000..0x73FFF ✓；64B 对齐 ✓；`self_addr` 往返校验 ✓；
  `__bss_end=0x4002dc0c` 与栈 0x4002ec00 间余量 4084B（≥ build.sh 要求 2KiB）✓；
- E902 未开 D-cache（crt0.S 使能全注释）⇒ .bss 直读直写，跨核可见无需 flush；
- startup 顺序属实（daemon.c:203-207：drdy_init 在 watchdog_init 后、
  startup_state_notify 前）。BL31 "无超时等待"侧不在本树，**[推断]未验证**。

### B8 [事实，低] E902 暖重启 clean_bss 清环（widx/resume_cnt 归零）；读端自检/计数需知。

### B9 [事实，重要] DRDY 全链路至今**无任何板上验证记录**，且当前板上 SCP 未部署 0005

verify-logs 无 `drdy-ring find/dump/selftest`、无 'DRYS' 命中；lane2 正式
SCP 只读复核（boot e864bd4a，镜像 b51ac23b）明确报告 **DRDY NOT_DEPLOYED**
（无过度声明）。fw-out 中存在 drdy-rebuild 产物，但未刷入板上当前 SCP。
上板部署 + 验证是投产前置条件。

---

## C. 接线与 40-pin 映射（v3：以实板 lane2 证据与官方手册为准）

- C1 [事实] **PL4=40-pin pin28、PL5=pin27 已由官方手册证实**：
  `e902/doc/e902/PINOUT-40PIN-ZERO3W.md`（用户手册 v1.0 §3.14，OCR 全表 40/40；
  辅以 §3.16 SPI/UART 表）明确 pin28=PL4(356)、pin27=PL5(357)，
  pin19=SPI3-MOSI(PE2)、pin21=SPI3-MISO(PE3)、pin23=SPI3-CLK(PE1)、
  pin11/13=UART2-TX/RX(PB0/PB1)。dts 中被注释的 gpio-line-names **非权威**
  （v2 报告据此降级官方映射的表述撤回）。DRDY 缺实板验证（B9）是独立事项，
  不影响映射证据。
- C2 [事实，实板 lane2，13ae6f8] 当前运行系统（acl5 内核 **#10**）中
  **UART2 与 SPI3 已启用**（2502000.uart→ttyS2、2543000.spi + spidev3.0/3.1，
  均无持有者）——缓存 DTS 的 `status="disabled"` 不代表运行系统（v2 的 C3
  据此撤回）。lane2 实测：
  - UART2 **11↔13 回环 3/3 PASS**（9600/512B、115200/4096B、1M/16384B，sha256 双端一致）；
  - **PB0(32)↔PB1(33) GPIO 双向 PASS**（经 11↔13 已知好线，电平跟随 + 10R+10F
    严格交替 + 时间戳递增）；
  - **PE2↔PE3（pin19↔21，MOSI↔MISO）双向 GPIO PASS** + spidev3 @1MHz 全双工
    **RX 完全回显 TX**（100kHz 被 BSP 拒 EINVAL，1MHz 正常）；
  - **PE1↔PE3（pin23↔21）未观测连通**：输出 handle 持有下电平恒 1、10 脉冲
    无响应、bias 探针显示节点浮空 ⇒ **开路**。
  **结论：实测外部连线与 19↔21 相符（即旧文档接法）；用户所述 21↔23 不能写成
  已被硬件证实的事实**——21↔23 之间当前未观测到电气连通，物理位置须人工核对杜邦线实际位置
  （lane2 报告原文同此结论，未判定硬件/驱动故障）。
- C3 [撤回 v2 结论] v2 的"不改 DTS/pinmux 则无法测试"与"需临时 dtbo"提案
  **不再需要**：运行系统已启用 uart2/spi3，lane2 已在不动持久配置的情况下
  完成 UART 回环、GPIO 边沿/时间戳计数、SPI 全双工回显三类验证（临时 unbind
  由外层 trap 保证 rebind 并验证复原）。
- C4 [建议，未执行] 剩余动作仅两项：(1) **人工核对杜邦线实际位置**（19↔21 vs
  23↔21）——纯物理检查，无软件风险；(2) 若需要 23↔21 视角补测，复用 lane2
  已修正的 cdev 框架（16B 事件帧逐边沿 drain、显式转 input 再 close、PB 对照组）
  即可，无需新方案。DRDY selftest 仍是免接线边沿验证方案（见 C5）。
- C5 [事实] drdy-ring selftest 本身即免接线边沿验证（R_PIO pull 下拉→上拉
  单一上升沿 + 时间窗校验），恢复 saved_pull/armed 逻辑已核；当前板上 SCP
  未部署 0005（B9），selftest 待部署后执行。

---

## D. 生产部署判定（v3）

| # | 项 | 等级 | 判定 |
|---|----|------|------|
| 1 | A2：abort 路径复位无完成轮询即 unmap | 高（证据不足，非已证危险） | **开放/阻塞**：现有候选仅诊断草案，不闭合；需 TRM 证据或设计超时恢复路径后方可称生产可用 |
| 2 | B6：CLIC 使能共享 PL 线对 fusb302/USB-C 的影响 | 高（未测量） | **阻塞 DRDY 投产**：板上测量（USB-C 事件 + /proc/interrupts + E902 ISR 行为） |
| 3 | B2/B1：读端错标确定复现、撕裂协议允许 | 中 | **阻塞"采信 dump 数据"**：应用 B3 候选（板上验证后）解除错标；撕裂由候选读法检测 |
| 4 | B9：DRDY 实板验证（当前板上 SCP 为 b51ac23b，报告 DRDY NOT_DEPLOYED） | 中 | **阻塞 BMI088 实装**（pin28↔PL4 映射已由官方手册证实，见 C1，不再阻塞） |
| 5 | A1 叙述错误 | 低 | 改写 0044 提交说明（触发点=SDIO 重调谐） |
| 6 | B7/B4/B5/C5 等已验证项 | — | 不阻塞 |

**宿主实验的能力边界（如实声明）**：x86_64 harness 只证明发布/覆写谓词逻辑、
oracle 分类与候选读法"0 错收"；**不能**证明 RV32 写端（`sw;sw;fence rw,rw;sw`）
与 ARM64 读端（volatile+两道完整系统屏障，/dev/mem 属性）之间的跨 ISA 内存序正确性，
也不提供任何硬件撕裂概率。板上验证仍是内存序与 B6/B9 的唯一途径。

**候选状态**：两个候选补丁均 **NOT APPLIED**（只写于 review-20261030/candidates/）；
**A2 仍开放**（现有候选仅诊断草案，不闭合 abort 路径 unmap 风险）。

**待验证清单**：BL31 notify 无超时假设；SOFT_RESET 完成与总线 master 停访存的
TRM 时序；CLIC/GIC 共享线路由；E902 侧风暴实际开销；板上 DRDY 部署与端到端。

## E. 工件与 provenance

- `tests/ring-wrap-test2.c` — v2 harness（双射编码 + 全范围 oracle + 确定性强制交织 +
  与候选同构的读法）
- `tests/counter-wrap-test.c` — 64 位撕裂读逻辑压力模型
- `tests/logs/v1-run-pre-fix.log`、`tests/logs/ring-wrap-test-v1-FLAWED.c` —
  **失败原始日志**（v1 编码缺陷与被撤回的 "156 torn" 结论的来源，保留备查）
- `tests/logs/v2-run1.log`、`tests/logs/counter-v2.log` — v2 运行输出
- `tests/logs/v3-run1.log` — v3（两道屏障版候选读法）宿主运行输出
- 外部证据（只读引用，未修改）：`e902/verify-logs/lane2-20261029T1757Z/`
  （REPORT.md、results.json，commit 13ae6f8）、
  `e902/doc/e902/PINOUT-40PIN-ZERO3W.md`、commit c07969f（0044 提交与部署）
- `candidates/mmc-idmac-reset-poll-DIAGNOSTIC.patch` — 诊断草案（基线=0044 前 vendor 源；
  不适用 acl5 post-0044；禁原位替换已部署 0044）
- `candidates/drdy-ring-candidate-validated-read.patch` — 读端候选（volatile+fence，
  与 harness 同构；板上未验）
- 实验原始目录：`/tmp/zreview-20261030/`
- 机器摘要：`findings.json`（v3）
- 供主 Codex 取用的副本：`/home/zyi/.local/state/zcode-build-host/a733-codex-20261030T1740Z/review/`
