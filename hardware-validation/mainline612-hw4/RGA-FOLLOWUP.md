# RGA 与解码器后续排查记录

2026-10-28；最终主配置 boot ID `f2df8de5-dd0b-40bd-ae56-d5fa776b24f2`。

**本页是检索时钟修补前的历史记录。随后通过单比特 A/B/A/B 定位了 LGC_CLK_ON 配置触发的随机坏像素；最新结论与16400次任务见 [RGA-ROOT-CAUSE.md](RGA-ROOT-CAUSE.md)。通用放大仍因采样规则未验收而禁止。**

本轮修复了 RGA 导入映射成功而 IDR 分配失败时未解除 DMA/GUP 映射的问题；只在成功映射后的 IDR 失败分支清理，避免重复清理早期映射失败。真实故障注入 128 次 FD 导入失败后，最后的用户 FD 关闭时对应 exporter 对象全部消失，RGA FD 此时仍保持打开；1000 次 GUP 导入失败返回预期 ENOMEM，随后 12 类正常任务通过。内存趋势仅作补充证据，没有 kmemleak 认证结论。

缩放的移位判定原先会漏过超过 8 倍但不足下一整数的尺寸。改用 u64 精确比例；原始 ioctl 测试 544→68 成功、数据精确且 IRQ+1，545/551/552→68 均返回 EINVAL、IRQ0、目的缓冲不变。两物理核分别通过；放大禁止仍保留。

原生解码器的 TRY_FMT 原先会改写 ctx->colmv_offset，可能影响已分配捕获缓冲的 DMA 区域。布局计算现为纯计算，只有成功的格式提交或 SPS 格式更新才提交状态；NV12/NV16/NV15/NV20 使用 u64 中间值并在赋给 u32 前检查，失败时保留当前格式。两物理核均通过 5 项 ioctl 检查；在 H264、HEVC、Main10 活跃捕获队列中插入 TRY_FMT 后，30/12/12 帧全部与 CPU 精确一致，实际 IRQ 分别增长30/12/12。

## 放大诊断结果

每行含 RGBA 和 NV12 各100次任务（两进程×50），共3200次实际硬件任务、46次像素失败，均保留原始数据。输入与越界哨兵未变。失败仍集中在左上方几行、少数列；这是一条定位线索，不是已确定根因。

| 单变量诊断 | RGBA 像素失败 /100 | NV12 像素失败 /100 |
| --- | ---: | ---: |
| baseline | 1 | 1 |
| frame-only | 3 | 1 |
| readback | 1 | 0 |
| delay1000us | 2 | 2 |
| root-cached | 2 | 2 |
| root-uncached | 0 | 4 |
| prefill-reference | 0 | 3 |
| reimport-after-write | 2 | 2 |
| observe-root-cached | 0 | 1 |
| observe-root-uncached | 2 | 4 |
| observe-x-only | 2 | 0 |
| observe-y-only | 0 | 0 |
| baseline2 | 1 | 0 |
| ram-clock | 4 | 1 |
| no-auto-reset | 0 | 1 |
| ram-no-auto-reset | 2 | 2 |

所有中断均含 FRM_DONE；改为仅帧完成中断、寄存器回读、延后1ms读回、写后重新导入、未缓存内存、预填正确输出、强制 RAM 时钟或调整正常帧尾自动复位，均未消除问题。未缓存源也在运算前后逐字节检查正确，输出仍会损坏。横向放大已复现；纵向单独放大200次无失败，样本不足以放行。

诊断时保留单物理核与 reset_error 保护，没有热卸载、强制系统复位、升压或取消温控。未缓存 CMA heap 是 root-only，初次普通用户打开失败的记录保留，随后使用匹配的 root-cached/root-uncached 对照，未改设备权限。所有诊断参数均未编入最终模块。

对照[当前上游 RGA3 实现](https://github.com/torvalds/linux/blob/master/drivers/media/platform/rockchip/rga/rga3-hw.c)的 FRM_DONE 收尾方式开展了对照试验，结果仍失败；没有把参考实现当作修复依据。快照及哈希保存在本轮证据目录。

## 最终回归与版本

RGA3 `c92d9a34210a326a3fe41d8095bf781ec8853fb7fe5160957b3002c66c19545f`；VDPU381 `f1bfdb3a66332ba4045117f9c4c30b48cc147207bd5682e2402f3465e0b1da92`。Image/DTB/MPP/GStreamer 独立运行环境保持原组合。每个 RGA 物理核分别验证1200次支持任务、500次放大拒绝和100次 fill 不支持；视频1080p及Main10、五组静态裁剪、SPS同会话裁剪切换通过。

最新主启动组合回归20秒 RT 最大 7µs；混合负载实际 302.375 秒，最高 50.846°C、RT 最大 6µs。九路加速任务逐项校验结果，原 CPU 上限和热阈值前后一致。1354个安装文件身份校验通过，四服务自启，无新增内核 fault/WARN，无诊断/压力测试进程残留。这些时长不等同24h、CTS或EtherCAT T1。

RGA26个和原生解码器23个源文件的完整补丁均零 fuzz 回放并比对一致，回放目录独立构建通过。构建路径可能影响二进制位值，部署以本轮 SHA256 为准。`patches/rga3-diagnostic-only.patch` 只用于复现诊断，**不应用到正式源码/默认构建**；正式源码 `extra/rga3/` 不包含诊断开关。

## 子代理与证据

已按用户要求停止旧 GLM/ZCode 入口，五次新审查都经 `source ~/deepseek.sh` 配置，旧会话未续接。旧工作总结见 `SUBAGENT-HANDOFF.md`。审查中的 CSC 宏误用判断因数值相同被排除；命令池本已清零，writel 本有顺序语义；没有把这些猜测当作修复。关于旧 RPS 状态的判断也未直接采纳：V4L2 控制状态可保留，coherent 分配会清零；IEP 不在该次 decoder 审查的实际范围。

结果副本见 `results/followup/`；完整原始证据目录：

`/home/zyi/Desktop/orangepi5-build/output/completion-20261027-205839/rga-followup-20261028-2009`

主组合恢复脚本为 `restore-accepted-extended.sh`，立即前一已验收硬件组合为 `restore-accepted-predeepseek.sh`。两者均校验 UUID/精确文件哈希并选择下次普通启动，不热卸载或自行重启。旧源包保留为 `hardware-validation-hw4-predeepseek-accepted-sources.tar.gz`（SHA256 24cde18f…）。多物理核同时调度、IEP运动场/额外模式、未连接外设及长时资格仍未完成，详见 README。
