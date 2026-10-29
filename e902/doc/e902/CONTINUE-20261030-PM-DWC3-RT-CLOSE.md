# DWC3 gadget RT 开销关闭报告（Zero3W acl6，2026-10-29 UTC 21xx / 本地 10-30 凌晨）

范围：仅处理遗留未关闭项「DWC3 gadget 中断线程单次约 1ms、满载占单核 79%、
RT 节流；现由 zero3w-usb-irq-pin 钉 CPU6 缓解，正式驱动级方案挂账」。
未触碰 A7Z/OrangePi5/crypto/MMC/DRDY/SCP/DVFS；未改 DTB/boot/SCP/SD/全局 RT 预算。
完整证据：`~/.local/state/zcode-build-host/a733-codex-20261030T1740Z/dwc3-rt/`
（REPORT.md v2 / results.json v2 / originals/ v1 原版 / scripts / logs）。

## 测量（30s iperf3 双向 -P2，临时 ACM+NCM gadget，marker 界定窗口）

单进程 Python 采样器（500ms deadline 节拍、观察器自钉 CPU7、解析器对真实
sched/debug 快照 8 CPU 逐值自检 PASS）。有效对照：

| 指标 | P4（pin 生效，CPU6） | U6（unpin） |
|---|---|---|
| 吞吐 | 2194/2193 Mbps | 755/754 Mbps |
| IRQ78 | 3174/s 全部 CPU6 | 662/s 全部 CPU0 |
| irq/78-s-dwc3 | 28.0s（CPU6 93%） | 27.2s（CPU0 92%） |
| 每 IRQ 线程 sys 时间 | 0.285 ms | 1.327 ms |
| rt_time 峰值 | CPU6 779.7ms | CPU0 765.5ms（本窗未捕获节流采样） |

## 归因（校准后）

1. **unpinned 塌陷主要由单核串行化解释**：硬件把 IRQ78 全部投递到单核
   （20508/20508 → CPU0），线程+softirq 跟随，单 A55 核 92% 串行处理全部包
   管线 → 吞吐塌 3 倍。U6 采样期未捕获 rt_throttled=1——**采样未捕获不等价
   整窗无瞬态节流**；有效数据支持的结论是"吞吐差异不只靠已观测节流解释"。
   探索窗口（observer-heavy，有扰动）曾实测 CPU0 rt_time 950.9ms +
   rt_throttled=1，与旧文档节流根因一致。
2. **A733 异构是实测存在的混淆因素**（CPU0-5=A55 ≤1.794GHz，CPU6-7=A76
   ≤2.002GHz）：每 IRQ 线程 sys 时间 0.285ms（A76）vs 1.327ms（A55），按字节
   1.69 vs 6.05 s/GB。每 IRQ 平均 CPU 时间不是单函数时长，受核/频率/事件
   批量（169 vs 219 KB/int）/字节量混杂——**不能量化声称差异"主要由异构
   解释"**。旧文档"单次约 1ms"在小核上是真实观测，非固定驱动开销的证据。
3. **hardirq 可见成本小**：6s 单流窗口 IRQ78 hardirq 平均 0.4µs、最大 2µs、
   合计 3.2ms；dwc3_event ≈5.3/int；primary forced-thread 线程占窗口 1.6%。
4. **源码声明撤回**：v1 "gadget.c 等无轮询/忙等待路径"不成立——
   `dwc3_send_gadget_ep_cmd`（gadget.c:389 起）轮询 DEPCMD_CMDACT，link 状态
   路径有 udelay/重试，正常完成/重新排队链可能触达。现有 tracepoint 计数
   无单函数 self-time：**不能排除某处轮询热点，也不能宣称 CPU 时间已全部
   归因为包处理**。保留结论：**没有证据支持"存在固定 1ms 驱动 bug"**（不等于
   "已证明没有 driver bug"）。function_graph 符号缺席记录为"跟踪入口不可用，
   原因未证明"（"因为内联"为推测，撤回）。
5. **IMOD**：上游 6.6 固定 imod_interval=1、无 DT/模块参数。hardirq/primary
   小只说明这些可见成本小，**不证明 IMOD 无收益**；本轮未尝试（不做
   liveDTS/MMIO），结论是"本轮无足够证据支持可安全验证的最小调优"，不推广
   为"永远不存在"。liveDTB/寄存器未动。

## 缓解正式化（overlay 集成，2026-10-29 UTC 夜新增）

- `userpatches/overlay/zero3w/zero3w-usb-irq-pin.sh` + `.service` 新增；
  `customize-image.sh` `Zero3wTweaks()`（仅 `BOARD=orangepizero3w`）安装并
  enable，安装/enable 失败 exit 1 传播为构建失败。策略与板上已实测部署一致
  （IRQ78→CPU6），未重编内核、未组装/刷写镜像。
- 脚本最小改动：`read -r nr rest` 内建读替代逐进程 fork 读 comm、`${t##*/}`
  替代 basename；守卫 = IRQ 号字段精确 `78:` 且 action 精确 `dwc3`、CPU6
  在线，否则无副作用等待（IRQ 不存在时等待）；不缓存 PID、不改全局 RT 预算。
  `irq_is_dwc3` 11 项 fixture 测试（含 IRQ178/前后缀/共享 action/缺文件）
  阳阴性全部正确。
- unit 依赖：旧 `After=multi-user.target`+`WantedBy=multi-user.target` 为
  已知排序环反模式，新版 `After=local-fs.target`。板上 `systemd-analyze
  verify` 新旧均无告警（静态 verify 未演示出旧式环，改动为预防性）。
- **板上正向验收**：备份旧文件至 `/root/usb-irq-pin-backup-20261029T220352Z/`
  → 停旧确认 → 原子安装（.new+mv）→ 板上文件 sha256 与 Git 一致 →
  daemon-reload/enable/start → 手动把 IRQ+两线程钉 CPU0 → **守护首周期主动
  恢复 aff=40 + 两线程 CPU6** → +12s 保持 → 守护仅 1 瞬态子进程（无 fork
  风暴）。gadget 移除后（IRQ78 无 dwc3 action）守护正确回到无副作用等待态。
  svc active/enabled，dmesg WARNING/Oops/BUG=0。
- **不声称**：新完整镜像已组装/冷启动通过；Buildroot（tina-zero3w）侧未
  集成未验证，不宣称两种 rootfs 均通过。

## 结论（明确停点）

**不产出内核补丁**：本轮没有找到可安全证明的最小驱动级修复。无单函数
热点证据（不能排除 DEPCMD 轮询等路径为热点，也未证明它们是热点）；IMOD
本轮证据不足（非"永远无收益"）；NCM 出 FIFO 属大规模厂商改造且正确性
不可本阶段证明；驱动内固化亲和只是把既有用户态 pin 搬进内核（属策略变化，
遵守"不把绑核当根治"）。以上均为"证据不足/不可安全验证"，**非"已证明
无 bug"**。

缓解保留并正式化：`zero3w-usb-irq-pin`（CPU6=A76）板上 active/enabled，
已进入 Noble/Debian 镜像构建路径。仅记录不改的观察：CPU7 亦为 A76 近闲
（17% busy / rt_time 13ms）。残余风险：CPU6 rt_time 780ms@2.2Gbps 接近
950ms 预算，更高负载余量未测；A55/A76 的频率与微架构贡献未隔离。

## 过程遗留（已全部清理/标注）

- 临时 gadget/接口/NM profile/iperf/采样器/tracing 状态全部恢复或删除；
  板上保留本轮自建服务的旧版备份 `/root/usb-irq-pin-backup-20261029T220352Z/`。
- configfs ncm.0 的 host_addr/dev_addr 实测 write-once（`opts->bound` 不回退）；
  卸绑后 UDC state 文件读数 `configured` **原因未解释**（可证明：无 driver、
  host 无设备、usb0 不存在、dmesg 干净；不作因果断言）。
- 本轮旧 shell 采样器与两版有解析缺陷的采样器原始样本全部保留并标注
  （observer-heavy / rt 字段缺 CPU0 且错位 / 无效窗口 U1-U3），未用于结论。
- Orin 本轮未使用；无新内核构建；仓库新增 overlay 文件与本文件更新。
