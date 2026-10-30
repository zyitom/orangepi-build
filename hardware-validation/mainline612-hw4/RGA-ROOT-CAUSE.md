# RGA3 放大问题：检索与单比特真机对照

2026-10-28。已定位随机坏像素的驱动配置触发点；通用放大仍未放行。

## 结论与来源

当前继承的 BSP 驱动在 `rga3_set_reg()` 中强制设置 `RGA3_SYS_CTRL` bit2（`LGC_CLK_ON`）。Armbian 在 2026-08-08 合并的[修正 62cb19df4666](https://github.com/armbian/linux-rockchip/commit/62cb19df4666be90ec42c750fbd91f115085665b)恰好撤销这个设置，说明它会造成放大边缘像素闪烁。修改及合并背景见 [PR #519](https://github.com/armbian/linux-rockchip/pull/519)。当前代码的原始赋值与补丁旧行相同。

同一板上、每次只启用一个物理核、同一启动内 A/B/A/B 实验表明：设置 bit2 会复现随机坏像素，清除 bit2 后相同数据不再复现，重新设置又恢复失败。这足以把已复现故障定位到**驱动寄存器配置触发的硬件运算异常**，优先修正软件；不能据此宣称芯片已经物理损坏，也不能推导内部电路机制或全电压范围可靠性。

先前只比较了官方 develop-6.1 寄存器生成代码，遗漏了 Armbian 的这项下游撤销。之前“根因仍未知”的结论被本轮证据更新；不是把先前无效的 RAM 时钟/帧尾复位试验重新算作修复。

## 真机证据

A 仅设置 bit2；B 仅清除 bit2。bit11 正常帧尾复位、IRQ、命令生成、原生 IOMMU、DMA 同步和内存布局均保持相同。每组含两个普通用户进程，分别对 RGBA 与 NV12 的 128×96→256×192 放大逐字节检查。输入 ROI 四周复制填充16像素/行，运算前后核验源数据，目的尾部保留哨兵。未缓存对照按 heap 既有权限以 root 运行，没有扩大设备权限。

| 物理核 / 配置 | 硬件任务 | 像素失败 |
| --- | ---: | ---: |
| core0，A1+A2，强制逻辑时钟 | 1600 | 18 |
| core0，B1+B2，恢复逻辑时钟门控 | 8000 | 0 |
| core0，B3，门控及未缓存 CMA | 1000 | 0 |
| core1，A1+A2，强制逻辑时钟 | 800 | 7 |
| core1，B1+B2，恢复逻辑时钟门控 | 4000 | 0 |
| core1，B3，门控及未缓存 CMA | 1000 | 0 |

共16400次真实硬件任务，IRQ 同量增长，全部含 FRM_DONE，无 CMD-only。A 合计25/2400失败；B 合计0/14000。每核内部的 A/B/A/B 都在同一 boot 内完成，两个物理核用独立普通重启验证，未同时启用共享域。所有源数据与输出哨兵检查通过，无新增 timeout、IOMMU fault 或内核 WARN。

core0 的18份失败输出全部落在 x=15..19、y=0..5，与此前随机坏像素的位置一致。core0 诊断 boot `23c2d9b7-06f4-4322-ada2-3b0e89b44cef`；core1 `3c776c16-48e8-469f-93d9-9bc6179a62bb`。

## 正式修正与保留限制

正式源码仅取消强制 LGC_CLK_ON，保留 FRMEND_AUTO_RSTN_EN，诊断参数不编入正式模块。bit2 与之前测试的 RAM_CLK_ON bit8、帧尾自动复位 bit11 是不同变量。

正式 RGA3 SHA256 `ca877c61c62db2b5304ed0fc248de3d32dec0bffc9735f57f0e6bd04191d359d`，配置 `clockfix-20261028`。本段#10启动为历史时钟修正验收；当前#12启动 `6f33c2cf-ba98-4f85-907b-911eca30e240` 与GPU修正/最新回归见下文及GPU报告。普通重启回到主 DT/原 Image/initrd，最终 boot `7fa90b40-2031-479d-a412-8da29f264f00`（此前同模块组合回归 boot 为 `a0d1feb9-c08a-4921-94b3-6c62438434e1`）。此前成功映射后 IDR 失败的清理、精确8倍边界、fence、finishing 和 reset_error 保护均保留。

**精确放大仍未验收，但判定依据已经修正。** 旧梯度输出三次均相同，与 CPU half-pixel 双线性参考最大差3。这份参考不适用于 RGA3 的实际 Bicubic 放大，不能据此认定第二个驱动缺陷，也不应把容差提高后算通过。最新依据来自 Rockchip 官方指南/TRM 和四种BIC模式的840次实物对照：完整性与重复输出均通过，LINEAR/CUBIC请求在同一硬件模式下相同，实际曲线和采样位置由硬件模式决定。精确系数、量化和相位契约仍未验证完整，正式模块继续拒绝放大。全部新结果与推断边界见 [RGA-BICUBIC.md](RGA-BICUBIC.md)。

[上游 RGA3 作者的测试说明](https://lists.infradead.org/pipermail/linux-arm-kernel/2026-May/1129968.html)也记录了放大取样的约两像素偏移；这为采样相位提供线索，并不证明本板结果已经正确。固定两核各自测试排除了 FAQ 中混用 RGA2/RGA3 算法导致帧间整体抖动的简单解释。

[Rockchip 原始提交 561aab30](https://github.com/rockchip-linux/kernel/commit/561aab30f22b)为低电压工作引入强制逻辑时钟。采用 Armbian 撤销后，需要在当前实际工作条件下复核负载与电源管理；没有刻意降压、升压、改温控或进行强制复位。任何本轮短时通过均不等同全电压/最高频/24小时资格。

另核对了[上游 IOMMU DTE fetch 时限修正](https://github.com/torvalds/linux/commit/8d4346ecd4950ae08cc76a6de327c264e846758c)。当前6.12.114源码的 `rk_iommu_enable()` 已设置 AUTO_GATING bit31，不能把它作为缺失修补；它处理的是已知阻塞问题，不能据此证明所有 IOMMU 路径均无缺陷。

## 回归、复现与恢复

core0 正式模块1200次支持任务、500次放大拒绝通过；core1 在诊断模块清除bit2时相同1200支持任务与500拒绝通过。组合回归20秒RT最大6µs；当前普通重启四服务自启，1357个安装文件身份一致，HEVC422仍IRQ0拒绝，无诊断参数与验证进程残留。

**混合负载首轮失败不能删除。** 首轮约95秒进度后观察到 `panthor [drm] job timeout`，Vulkan `vkCreateDevice` 返回-3；RGA最后一轮12项仍通过，未见RGA timeout或IOMMU fault。当时尚不能证明GPU故障与RGA改动的关系；后续零RGA任务隔离见下文。原测试脚本清理压力子进程时超时，未写出最终结果；完整失败日志、当时任务日志和最后进度均保留。脚本现及时保存首个失败，使用独立进程组清理负载，并处理无温度样本的早期失败；真实人工失败注入5.15秒退出，预期FAIL结果落盘，无压力进程残留，不计作硬件失败。

普通重启后同一RGA模块复测302.269秒通过（RGA482×12任务，OpenCL114轮，Vulkan610轮，NPU26批，Crypto123轮，HEVC364轮，Main10305轮，两类编码各155轮），最高49.923°C、RT最大5µs，频率/温控前后一致。这次PASS不消除首轮失败，GPU长期稳定性仍未验收。

GPU后续隔离已证明执行RGA任务不是必要触发条件：旧#10从普通重启到247.571秒失败，RGA IRQ始终0。对应GPU trace在超时报出前10秒观察到1909次运行/1909次完成，无已运行未完成任务，支持计时误报方向。现已回移上游per-queue计时及三项配套修正到#12，保留真正5秒超时与同步清理；#11的303秒和601秒测试分别通过，最终#12的303.735秒隔离测试也通过。不同版本/测试时间不累加；长期稳定性仍需保留边界。详细代码依据、故障记录与最终混合回归见 [GPU-ROOT-CAUSE.md](GPU-ROOT-CAUSE.md) 和 `results/panthor/`。

完整原始证据：`/home/zyi/Desktop/orangepi5-build/output/completion-20261027-205839/rga-clockfix-20261028-2140/`。包括固定提交快照与哈希、每次输出日志、失败实际/参考二进制、A/B驱动源码和构建记录、逐组结果。`results/clockfix/` 保存精简结果。

`patches/rga3-vendor-to-6.12.patch` 为当前正式完整移植补丁，26文件零 fuzz 回放后与源码一致且独立构建通过。可选 `patches/rga3-diagnostic-only.patch` 默认仍使用正式门控配置；root-only `diagnostic_force_logic` 可重现原设置，`diagnostic_upscale` 可在研究中临时允许放大，均不参与默认构建。`patches/rga3-clockfix-original-ab.patch` 精确还原硬件 A/B 的 throwaway 源码（零 fuzz 回放一致），配套 `tests/rga3-clockfix-{ab,core1-ab}.py` 和 `tests/rga3-clockfix-observer.cpp`。原始 throwaway 模块以反向命名 `diagnostic_clear_logic` 控制，源码与二进制另存证据目录，勿混淆开关方向。

当前恢复入口 `restore-accepted-extended.sh`（#12）；立即前一#10组合 `restore-accepted-prepanthor.sh`，更早的时钟修正前组合 `restore-accepted-preclockfix.sh`。脚本只选择已验哈希的启动文件/模块，不热卸载或自行重启。前一源包保留为 `hardware-validation-hw4-preclockfix-sources.tar.gz`，SHA256 `50e1512ae17b841eb096c0888ccd7ae7331f601b618943472a02623a4ea582bb`。

本轮使用 `source ~/deepseek.sh` 启动新的只读审查。一次宽范围审查达到14轮上限，未算作完成；随后聚焦源码摘录的全新审查完成，主代理独立核验并执行全部构建与真机测试。未续接旧 GLM/ZCode 会话；未采纳“Armbian撤销等同Rockchip已采用”的错误推广。
