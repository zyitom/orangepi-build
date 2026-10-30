## 一、是否缺少候选补丁机制

是，两项修复都不在当前树中，但缺口性质不同：

- **补丁1（ac5b392a，queue_reset_timeout_locked 条件反了）**：它把“仅在超时计时器运行中才重置”从错误的条件改成正确条件。可是从给出的片段看，当前超时入口仍是 `queue_timedout_job(struct drm_sched_job *)` 的 **per-job 形态**，而补丁操作的是 `queue->timeout.remaining`、`queue->timeout.work`、`queue_timeout_is_suspended()` 这套 per-queue 设施；片段中的队列结构又出现 `remaining_time`/`timeout_suspended` 字段，说明它处于两套设计的交界，字段命名与补丁快照不一致。因此当前代码**缺少该修复，但未必存在可挂接的同一函数**，不能当作可直接套用的补丁；必须先核对确切版本、符号与 per-queue 超时是否已进入本树。
- **补丁2（6f53bcb4，termination 失败后重置 queue slots）**：这是超时后的状态清理加固，依赖 `cs_slot_reset_locked()` 与 suspend 路径；当前 timeout handler 只做 `queue_stop/queue_start`、置 `group->timedout` 并投递 `term` 工作，**没有**对应的 slot 手动重置。是否可套用同样要先确认符号存在。

## 二、对“频繁建毁 context + spurious timeout”的解释力

- **补丁1：若 per-queue 超时已存在，机制上高度贴合**。频繁创建/销毁 context 会放大 group/queue 的 suspend/resume 次数；旧条件在“计时器已挂起”时反而重置计时器，可能在 GPU 实际空闲、队列未被 FW 调度时触发超时，表现为“spurious timeout → group terminated → 后续 vkCreateDevice(-3)”。但**当前片段显示的是 per-job 回调**，该机制的直接解释力接近零；它只能作为“上游已知超时记账易错”的旁证，不能证明本内核有此缺陷。
- **补丁2：解释力低**。提交信息本身说实践中因 hang 后会清零 RW 段，“in practice that's not a problem”；它最多解释**首次超时/复位之后**的 CS 输入残留，进而导致后续初始化失败，不能解释第一次 timeout 的来源。

## 三、尚不能推断的事项

1. 本内核是否已含 per-queue 超时重构，以及补丁1是否有对应代码路径；
2. 那次 timeout 是真空闲误报，还是 FW/job 真未完成；缺少触发时的 queue suspended 状态、fence seqno、csg slot、FW 状态；
3. `vkCreateDevice(-3)` 是 timeout/reset 的后果，还是独立的资源、VM、内存或编译路径失败；
4. “约95秒失败”和“173.85 启动秒 timeout”的时钟基准与先后因果——二者可能不是同一时间轴；
5. 频繁建毁 context 是诱因还是同一负载的伴随现象；单次 boot、单次失败不足以定频；
6. PREEMPT_RT 下固件/中断线程的调度延迟、内存压力、IOMMU 映射抖动等共享因素是否参与；
7. 300 秒重跑是否复现，以及失败是否固定在同一迭代/同一启动时刻。

## 四、能否归咎 RGA bit2

**不能。** 现有事实是：仅清 RGA 本地 `SYS_CTRL` bit2；无 RGA 超时、无错误像素、无 IOMMU fault、无内核 WARN；Panthor 超时发生在另一驱动/另一设备节点。二者最多共享内存压力、IOMMU 与 CPU 调度等间接资源，当前没有任何直接因果证据。首轮 95 秒失败应作为样本保留、不擦除，但不能据此把 GPU 现象归因于 RGA；同理，也不能因 c92 曾有 30 分钟成功就反证本次与 RGA 无关——样本量都不够。

## 五、后续最小 A/B

保持“只改一个变量、同镜像、同负载顺序、同热起点、每次 300 秒、至少 3 次”：

1. **RGA 因子**：A=当前清 bit2，B=不清（或 c92 基线），其余完全一致；比较 panthor timeout 次数、`vkCreateDevice` 结果、dmesg、group/queue 数量与失败迭代。若两者都出现，RGA 基本排除；若仅 A 出现，仍需重复确认。
2. **负载拆分**：GPU-only、RGA-only、混合三组，判断超时是否随 GPU context 建毁频率走，而非随 RGA 走。
3. **内核因子**：先静态核对本树是否含 per-queue 超时及 `cs_slot_reset_locked`；若不含，补丁1不可测，**不要**为 A/B 回移整套重构；若含，则单变量只加补丁1。补丁2仅在符号与路径匹配时单独测试。
4. **观测而不改保护**：保留现有超时与复位逻辑，仅用已有 tracepoint/日志记录超时值、触发时队列挂起状态、fence 与 csg 状态，以区分真超时与误报；不关闭保护、不动电压、不盲套较新 MMU 补丁。

在上述完成前，结论应保持为：**存在上游已知的超时/复位薄弱点，但当前证据不足以把它认定为本机故障原因，更不足以归咎 RGA。**
