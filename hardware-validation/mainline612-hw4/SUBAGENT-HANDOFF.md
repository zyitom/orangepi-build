# 当前模型续接与旧子代理总结（2026-10-29）

用户最新要求：后续由当前模型直接执行，不调用旧 zcode/glm/deepseek CLI，也不创建新的模型子代理。本轮构建、修复、部署和测试均按此执行。

旧子代理提供了部分源码审查、官方变更线索和候选适配意见。轮数/时间/token到限且无最终产物的工作不计完成；离线构建也不计硬件通过。实际结论以当前模型源码对照、真实 Module.symvers 编译和板端结果为准。

本轮已把旧7.3候选的问题具体化并修正：NPU IOMMU多PD及probe supplier引用生命周期；VDEC复合控件原生类型；MPP独立fault notifier及raw锁生命周期；Crypto真实统计；RTC真实AF事件通知；ES8388/I2S1板级节点。保留原始失败证据，没有屏蔽WARN、IRQ、复位、温控或误差检查。

旧“PM设备阶段卡死”已由板端持久记录纠正：测试实际返回，主机直连profile当时autoconnect=no。现已启用自动重连，6.12设备级与7.3五级回调都完成，7.3恢复后计算复测通过。实际固件深睡眠需独立证据。

本轮完整状态见 [../mainline73-hw5b3/CURRENT-VALIDATION.md](../mainline73-hw5b3/CURRENT-VALIDATION.md)。7.3源包为相邻 mainline73-hw5b3；mainline73-hw5 是保留的旧#2构建候选。6.12 #14恢复见 rtc14-profile。

仍保留的限制：RGA放大和默认compact10bit步幅契约未验收；MobileNet严格FP32对照2/1000超阈值（官方主机模拟器此前复现，三核输出逐位一致）；多物理核共享域调度、IEP运动画质、未实现密码算法及未接外设不能计通过。所有容差与保护保持原定义。
