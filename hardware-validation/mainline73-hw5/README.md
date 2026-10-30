> 2026-10-29 更新：本目录是保留的 #2 历史构建候选，不代表当前板端状态。当前模型直接续接后的源码、部署、数值测试及恢复见 [../mainline73-hw5b3/CURRENT-VALIDATION.md](../mainline73-hw5b3/CURRENT-VALIDATION.md)。旧子代理入口已停用。

# Linux7.3硬件驱动候选：仅构建通过，未真机验收

首次`7.3.0-hw5 #1`已实际启动，但MPP/RGA产生WARN、NPU供应IOMMU恢复发生总线异常。普通回退已成功选择经过测试的6.12完整配置，之后重启停在关机；SSH关闭、ICMP仍响应。后续已恢复并确认6.12五服务及数值回归；再做pm_test devices时失联，当前需先恢复并诊断PM。完整测试状态、边界和依据见相邻[ALL-DRIVERS-STATUS.md](../mainline612-hw4/ALL-DRIVERS-STATUS.md)。

这里是后续**离线修正版`7.3.0-hw5b #2 SMP PREEMPT_RT Thu Oct 29 03:43:34 CST 2026`**。Image、原生模块、五个外部模块全部使用-j2编译，并对真实Module.symvers链接通过。五个组件还从此发布目录复制到干净目录重编译/链接通过（results/published-source-build-proof.json）。未部署此修正版，未测试其probe/计算/PM/重启，不能称已修复硬件故障。

固定来源：[官方Linux7.3源码](https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.3.tar.xz)，SHA256 `87363c24f10e06321eb362765521094e94471f6bff8bce2d6b3e40f39f004953`，已对照官方sha256sums.asc。`results/source.json`保留原始校验来源。

`patches/linux-7.3-hw5b.patch`包含七个内核文件：真实IOMMU/PMU桥、Hantro布局/JPEG适配，以及此次组合NPU IOMMU三电源域依赖与RGA错误通知。对官方源码零fuzz回放，七文件逐字一致。没有伪造EXPORT_SYMBOL、GKI成功桩或覆盖DMA cookie。外部完整源码位于`extra/`：

- RKNPU0.9.8：保留真实DRM GEM、fence、DMA/PM/温控、域0约束、两档750mV OPP；适配7.3 hrtimer、DRM字段、命名空间、raw-pfn vmf_insert_mixed接口。Rocket未配置，不允许共同占有NPU。
- RGA1.3.13：保留逻辑时钟修正、单物理core0、放大保护、单引擎策略/10bit字节stride校验和真实同步；新provider atomic notifier在退出时同步注销，传递raw IRQ状态，保留页故障报告、硬件ACK和错误后禁止提交保护。
- MPP：保留实际编码器、JPEG、IEP2、原生devfreq/温控/PMU/IOMMU；使用7.3公开devfreq-governor头和有效中断注册。`mpp_dev_irq`先调用rkvenc_irq清中断，再将完成放入队列，不需要NULL thread_fn的ONESHOT。
- Crypto：使用7.3原生SM3 context/library和sm3模块，未混入6.12的sm3 fallback源码。
- VDEC：完整官方7.3驱动，仅保留已验证布局/crop/TRY_FMT/SPS保护；使用原生7.3复合控制验证，不使用6.12兼容控制结构。

DTB从已验证#13派生：仅12个CPU OPP的status禁用超出现有1.8/1.2GHz上限的频率（低频OPP保留用于温控），以及组合IOMMU的power-domains/names两项。其他全部属性、保留内存和电压保持原值；变化清单在`results/dt-exact-diff.json`。NPU IOMMU映射4组MMIO、3条IRQ，涉及NPUTOP/NPU1/NPU2，provider必须在访问任何bank前通过runtime-PM device links持有全部域。是否充分修复原异常仍需真机验证。

在单独解包的官方源码目录进行离线复现：

```bash
patch -d /path/to/linux-7.3 -p1 --fuzz=0 < patches/linux-7.3-hw5b.patch
cp kernel.config /path/to/linux-7.3/.config
make -C /path/to/linux-7.3 ARCH=arm64 CROSS_COMPILE=/absolute/path/aarch64-none-linux-gnu- -j2 olddefconfig
./build.sh /path/to/linux-7.3
```

构建脚本只构建，不部署。不要套用首次hw5的旧精确hash/UTS gate来启动hw5b。未来部署需独立镜像、modules目录和initrd，重新绑定精确版本/哈希、CPU范围/温控与回退，再做普通启动及数值回归。当前板子在后续6.12 pm_test devices后失联，故没有生成自动选择此未验收候选的启动入口。RTC事件修正在独立rtc-event-candidate/，未包含于本hw5b Image，不可混为已部署或已实测。

原始输出：`/home/zyi/Desktop/orangepi5-build/output/completion-20261027-205839/all-drivers-20261029-014524/linux73/install-b.tgz`，756个安装文件及模块SHA256在`results/install-manifest-b.json`。本目录源文件SHA在`source-files.json`。源码路径影响ELF元数据，不宣称其他目录重编译的ELF全文件哈希必然相同。

子代理仅以`source /home/zyi/zcode.sh`新会话执行。最后一次为无工具、嵌入diff的有界源码审查，原报告与主代理逐条核对在`results/fix73-review*.md`。不完整审查和猜测均未标成通过，也不替代硬件验证。
