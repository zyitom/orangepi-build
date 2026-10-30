# 全驱动更新与硬件测试当前状态（2026-10-29）

当前模型已直接接管，旧 zcode/glm/deepseek 及模型子代理停用。总结见 [SUBAGENT-HANDOFF.md](SUBAGENT-HANDOFF.md)。

**本轮主测试已在最新mainline7.3配置完成，详细结果、驱动来源、修正依据和未完成边界统一见 [../mainline73-hw5b3/CURRENT-VALIDATION.md](../mainline73-hw5b3/CURRENT-VALIDATION.md)。** 相邻 mainline73-hw5 是保留的旧#2构建候选，不能混作当前#3结果。

302.927秒CPU/GPU/RGA/三NPU/视频/Crypto混合通过；1GB内存、20通道20000次DMA、8CPU实际KVM、CAN内部回环、ADC/PMU/存储/硬件RNG、完整媒体数值与负面测试均有原始证据。RKNN2.5.0 C/Python/FP16/INT8/外部DMA接口可用，GLES/Vulkan图形与计算/OpenCL可用。ES8388仅零播放、时钟和DMA通过，无环境录音或模拟音质结论。

7.3五级PM回调、恢复后数值通过；首次实际PSCI深睡眠26.777秒由RTC在目标分钟唤醒，IRQ+1/事件0x1a0，之后GPU/三NPU/RGA/HEVC/Crypto23KAT和音频复测通过。第二次实际睡眠54.085秒同样由RTC正常唤醒；最终普通重启boot6ec5bcfe完成GPU/三NPU/HEVC/RGA/Crypto/音频/真实RTC事件复测，服务active、taint4096，保留7.3为默认配置。

RTC AF事件补丁已在6.12 #14及7.3真实整分钟测试验证，已不是“尚未部署”。之前6.12 devices持久结果证明5.268秒返回，旧“驱动卡死”说法不成立；主机直连autoconnect已修复。唯一串口读者PID1964976，日志在本轮原始目录serial.log，不另开读取。

本目录仍保存6.12 LTS源码、历史测试和完整回退。**当前6.12恢复配置为 #14 RTC修正版**，独立Image e0024b75…，旧#13 Image/DT/全部快照保留。`sudo /usr/local/lib/rk3588-rtc14/restore-current14.py --check-only`检查，去掉参数选择下一次普通启动；已多次实际执行并启动、数值验证通过。详细见 [rtc14-profile/README.md](rtc14-profile/README.md)。

7.3完整恢复新增 `/usr/local/lib/rk3588-hw5b3/restore-current73.py`，快照3781文件、约1.127GB内容，含所有模块、启动文件、固件、服务与隔离用户库；主机归档每个内容哈希已核对。恢复不热卸载、不自动重启；实际选择/重启证据见当前7.3报告。

尚未验收：RGA放大精确采样和默认compact10bit步幅契约；MobileNetV2严格FP32 oracle2/1000超阈值（各NPU核逐位相同，主机官方模拟器此前复现）；多物理核共享IOMMU/电源调度；IEP运动画质；SM4/RSA等未实现硬件后端；最高频/CTS/长期老化。只有电源、网线、串口，外部显示、摄像头、USB/PCIe/NVMe、CAN/EtherCAT、音频环回、RTC备用电池缺实物条件；watchdog无可靠停止条件未打开。未通过盲刷引导固件处理TFA/OP-TEE接口问题。

原始证据目录：`/home/zyi/Desktop/orangepi5-build/output/completion-20261027-205839/resume-current-model-20261029-121920`。更早原始失败与源码仍在 all-drivers-20261029-014524 及其前序目录；中间状态文件已更新，不将脚本旧模块名/过长路径/IRQ假设错误抹成硬件成功原件。
