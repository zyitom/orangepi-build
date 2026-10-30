# Panthor 超时：隔离复现、上游依据与回移对照

2026-10-28。原始证据目录：`output/completion-20261027-205839/rga-gpu-repair-20261028-2220/`。最终验收范围见 `results/panthor/acceptance.json`。

## 直接观察与归因边界

旧 #10 在普通重启后的 GPU 隔离负载中再次失败：boot `194a0ea9-5dbd-4697-9da7-9ed070bbae72`，两路 Vulkan、两路 OpenCL 不断创建/销毁上下文，同时运行八核 CPU 校验、256MiB VM 压力和 CPU4/优先级95 的 cyclictest。247.571秒时 Vulkan 初始化返回 -3，内核报 `panthor ... job timeout`。Vulkan 完成4528轮、OpenCL834轮，RGA IRQ从0到0，最高51.769°C，RT最大5µs，频率上限和热阈值未变。

因此，**执行 RGA 缩放任务不是 GPU 超时的必要条件**。这不是凭模块加载清单作推断，而是 fresh boot 到失败期间没有 RGA 硬件任务。它不排除所有共享电源/内存因素，但排除了“必须运行 RGA 才触发”的解释。

命名 ftrace instance 记录 GPU scheduler 事件。报错时间329.617890s；此前10秒有1909条 `drm_run_job` 和1909条完成记录，按 fence 配对未发现报错时仍待完成的已运行任务，最近一次完成在329.614655s。该现象与误报超时相符；trace 有环形覆盖、fence地址可能重用，因此把它作为支持证据，不单凭计数宣称已看见计时器内部竞态。原始 trace 和分析程序结果保留。

## 可核对的上游修正

- [345c5b7cc0f8](https://github.com/torvalds/linux/commit/345c5b7cc0f85cc20e166f97ac2ff219add55707)：把超时改为由 Panthor 锁保护的 per-queue delayed_work。上游明确指出 `queue_run_job()` 与调度路径调用无锁的 `drm_sched_suspend_timeout()` 会竞争，且完成任务后计时可能不重置。旧6.12源码具有这些对应路径。
- [ac5b392a8c35](https://github.com/torvalds/linux/commit/ac5b392a8c355001c4c3f230a0e4b1f904e359ca)：任务有进展时只重置正在运行的计时器，修正上述提交的条件判断。
- [6f53bcb4fe66](https://github.com/torvalds/linux/commit/6f53bcb4fe66967fd4a82547062e2ae98058eea6)：组终止失败时仍复位队列槽，避免保留旧输入状态。
- [657803cbcafd](https://github.com/torvalds/linux/commit/657803cbcafde8caf11d207b042384577a3d5f17)：异步完成检查可合法地重新启用计时器，释放队列时的旧 WARN 断言因此不成立。保留无条件 `disable_delayed_work_sync()`，在释放 scheduler 和队列前同步取消/等待。

移植保留6.12已经具有的 IRQ-safe fence 锁和单参数 `drm_sched_start()`，没有带入新版 fdinfo API。真正超时仍经 `drm_sched_fault()` 处理，`JOB_TIMEOUT_MS=5000` 不变。通用 scheduler 的计时设为 MAX_SCHEDULE_TIMEOUT 是为了由私有5秒计时器独立控制，不是移除错误保护。未注入故意卡死的 GPU 指令，因此不能宣称已实测所有复位/超时故障分支。

仅改 `drivers/gpu/drm/panthor/panthor_sched.c`。配置及模块导出符号CRC与#10完全一致；Panthor是内建驱动，使用独立 Image 普通重启测试，没有热替换GPU模块。原#10 Image、vmlinux、配置、符号表、全部旧日志和源包均保存。最终#12的四修正源码 SHA256 `0ca7e1b1106b53e346576e090d8f3633b3d3e3b500e54b2b08346abeaca72042`；零fuzz回放与实际构建源码一致。

## 已测对照与最终版本

三修正 #11 的相同300秒测试303.492秒通过：Vulkan5603轮、OpenCL1032轮，RGA IRQ增量0，最高52.692°C、RT7µs。#11随后601.721秒追加也通过（Vulkan11021/OpenCL2072，最高54.538°C、RT6µs）。这些与四修正#12结果分开保存，不能把不同内核的持续时间相加成为最终版本的单次测试。

最终#12：`#12 SMP PREEMPT_RT Wed Oct 28 23:13:03 CST 2026`，Image SHA256 `19b0c598a4ffea6efd1af5db5a105c6f0ce6b9b1f85f23575f8ca5426667af84`。详细 GPU 隔离、普通重启、混合负载及组合回归以 `results/panthor/` 最终记录为准；短时对照不等同24小时、所有频率或CTS资格。

恢复脚本同时恢复 MPP service 的精确构建号条件、MPP/RGA loader和CPU matcher，避免只换Image后服务跳过。当前组合 `restore-accepted-extended.sh`，立即前一#10组合 `restore-accepted-prepanthor.sh`；均校验根UUID和文件哈希，支持 `--check-only`，只选择下一次普通启动，不热卸载或自行重启。

本轮只通过 `source ~/deepseek.sh` 开新子代理会话。编辑尝试达到35轮上限，不算完成；后续只读审查完成，发现的重复调用已删除。主代理逐条核对审查意见，拒绝了“没有RGA任务意味着没有GPU任务”的错误推论，完成剩余回移、构建、部署和真机验证。没有续接旧GLM/ZCode会话。

最终实测：#12隔离303.735秒通过（Vulkan5517、OpenCL1016，RGA IRQ增量0，最高55.461°C、RT7µs）；恢复正式RGA的独立普通启动302.16秒混合通过（RGA5760任务及其余八类数据校验，最高54.538°C、RT7µs），组合回归20秒RT5µs。最终启动 `6f33c2cf-ba98-4f85-907b-911eca30e240`，1374文件身份正确，四服务active、taint4096仅树外模块、无新内核故障、无诊断参数/工作进程/自有trace实例残留，原生网卡和EtherCAT暂停状态保持。
