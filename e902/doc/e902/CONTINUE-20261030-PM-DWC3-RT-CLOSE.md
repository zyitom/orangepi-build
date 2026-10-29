# DWC3 gadget RT 开销关闭报告（Zero3W acl6，2026-10-30 UTC）

范围：仅处理遗留未关闭项「DWC3 gadget 中断线程单次约 1ms、满载占单核 79%、
RT 节流；现由 zero3w-usb-irq-pin 钉 CPU6 缓解，正式驱动级方案挂账」。
未触碰 A7Z/OrangePi5/crypto/MMC/DRDY/SCP/DVFS；未改 DTB/boot/SCP/SD/全局 RT 预算。
完整证据：`~/.local/state/zcode-build-host/a733-codex-20261030T1740Z/dwc3-rt/`
（REPORT.md / results.json / scripts / logs）。

## 测量（30s iperf3 双向 -P2，临时 ACM+NCM gadget，marker 界定窗口）

单进程 Python 采样器（500ms deadline 节拍、观察器自钉 CPU7、解析器对真实
sched/debug 快照 8 CPU 逐值自检 PASS）。有效对照：

| 指标 | P4（pin 生效，CPU6） | U6（unpin） |
|---|---|---|
| 吞吐 | 2194/2193 Mbps | 755/754 Mbps |
| IRQ78 | 3174/s 全部 CPU6 | 662/s 全部 CPU0 |
| irq/78-s-dwc3 | 28.0s（CPU6 93%） | 27.2s（CPU0 92%） |
| 每 IRQ 线程 sys 时间 | 0.285 ms | 1.327 ms |
| rt_time 峰值 | CPU6 779.7ms | CPU0 765.5ms（本窗无节流采样） |

## 归因

1. **A733 异构**：CPU0-5 = A55（0xd05，≤1.794GHz），CPU6-7 = A76（0xd0b，
   ≤2.002GHz）。pin 恰好把管线钉在 A76。每 IRQ 成本 0.285ms（A76）vs
   1.327ms（A55）= 4.65x（按字节 3.6x）——旧文档"单次约 1ms"是 A55 上的
   真实包处理成本，不是驱动固定开销。
2. **unpinned 塌陷机制**：硬件把 IRQ78 全部路由到单核（20508/20508 → CPU0），
   线程+softirq 跟随；单 A55 核 92% 串行处理全部包管线 → 吞吐塌 3 倍。
   U6 全窗无 rt_throttled=1 仍塌陷，说明节流只是更重负载下的次生现象
   （探索窗口曾实测 CPU0 rt_time 950.9ms + rt_throttled=1）。
3. **hardirq 可忽略**：6s 单流 profile：IRQ78 hardirq 平均 0.4µs、最大 2µs、
   合计 3.2ms；dwc3_event ≈5.3 个/中断；线程内主导成本是每事件包处理
   （NET_RX/TX softirq + dwc3 事件分发 + NCM/TCP），与字节量成比例。
4. **forced-threading 两级链**（RT 对带 primary handler 的 threaded irq 生成
   secondary `irq/78-s-dwc3`）：primary 线程实测仅 1.6% 窗口时间。
5. **IMOD**：上游 6.6 固定 imod_interval=1、无 DT 参数可调；聚合只能省
   hardirq/wakeup 固定开销（占比极小），不是可证明修复。liveDTB/寄存器未动。
6. 源码复核 drivers/usb/dwc3/gadget.c 与 bsp 胶水层：无轮询/重复工作/忙等待。

## 结论（明确停点）

**不产出内核补丁**：不存在可安全证明的最小驱动级修复。聚合无收益基础、
双线程链开销 1.6%、NCM 出 FIFO 属大规模厂商改造且正确性不可本阶段证明、
驱动内固化亲和只是把既有用户态 pin 搬进内核（属策略变化，遵守"不把绑核
当根治"）。

保留缓解：`zero3w-usb-irq-pin`（CPU6 = A76）继续生效（active，aff=40）。
仅记录不改的观察：CPU7 亦为 A76 且近闲（17% busy / rt_time 13ms），如未来需
把 USB 管线与桌面分离可作候选。残余风险：CPU6 rt_time 780ms@2.2Gbps 已接近
950ms 预算，更高负载余量未测。

## 过程遗留（已全部清理/标注）

- 临时 gadget/接口/NM profile/iperf/采样器/tracing 状态全部恢复或删除；
  dmesg WARNING 计数 0。configfs ncm.0 的 host_addr/dev_addr 实测 write-once
  （`opts->bound` 不回退）；卸绑后 UDC state 文件读数 `configured` 为陈旧读数
  （无 driver、host 无设备、dmesg 干净）。
- 本轮曾用旧 shell 采样器与两版有解析缺陷的采样器，其原始样本全部保留并标注
  （observer-heavy / rt 字段缺 CPU0 且错位 / 无效窗口 U1-U3），未用于结论。
- Orin 本轮未使用；无新内核构建；仓库仅新增本文件。
