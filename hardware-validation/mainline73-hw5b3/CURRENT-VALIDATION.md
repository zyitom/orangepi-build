# 当前底层硬件验证（2026-10-29）

当前模型直接执行本轮修复、构建、部署和测试；旧 CLI / 模型子代理已停用。旧工作总结见 [../mainline612-hw4/SUBAGENT-HANDOFF.md](../mainline612-hw4/SUBAGENT-HANDOFF.md)。

本轮主测试配置：**7.3.0-hw5b #3 SMP PREEMPT_RT Thu Oct 29 12:27:57 CST 2026**，boot `4638c0d3-9905-4e8f-8002-ab2050aee925`。主测试结束时 taint4096，仅树外模块标记，无新增 WARN/Oops/页故障。最终普通重启为boot `6ec5bcfe-dbf2-47c4-be10-58533abf3175`，数值/RTC/音频复测通过；实际深睡眠另见下方最新状态；不能把有保护限制的配置写成整颗SoC所有功能均验收。

原始证据：`/home/zyi/Desktop/orangepi5-build/output/completion-20261027-205839/resume-current-model-20261029-121920`。`results/evidence-index.json` 列出板端结果副本，失败原件保留。

## 已验证的范围

| 硬件/接口 | 本轮 7.3 实测与判据 |
|---|---|
| GPU Mali-G610 | GLES 像素、Vulkan 图形和1024字计算、Rusticl OpenCL数值验证；实际设备身份检查；300秒混合并行 |
| NPU 三核 / RKNN | C/Python/FP16 MatMul独立及三上下文并行，目标核IRQ核对；INT8每核50次、512个int32输出逐项精确；两种外部DMA布局每核各20任务及24个负面输入拒绝；自动温控降到100MHz时三核数值正确、恢复200MHz |
| RGA3 | 80组支持格式/8组拒绝、80个显式合法字节步幅YUV10任务、12类已有变换数据检查；不支持的输出与非法步幅提交前拒绝、IRQ0/哨兵不变 |
| 原生 RGA2 | 64×48图案复制和90°旋转，各12288字节逐字一致，硬件IRQ总增量2 |
| 视频解码 | Hantro/VDPU H264、HEVC含Main10/B帧、AV1、VP8、MPEG2；CPU像素oracle；1080p、裁剪偏移、同上下文SPS切换、复合控件维度/flags及不支持profile拒绝；VP8/MPEG2/H264额外各3帧IRQ+3 |
| 视频编码 / JPEG | H264/HEVC各1080p30帧质量MSE≤25；JPEG当前物理核0编码，亮度MSE≤1/maxabs≤2、四象限Cb/Cr精确和IRQ+1；JPEG解码覆盖420/422/444及预先声明误差 |
| IEP2 | 3输入帧的静止场输出2帧，36864字节与CPU参考逐字一致并有真实IRQ；I1O1T明确拒绝，IRQ0、输出0；运动画质未验收 |
| 独立 Crypto DMA | 固定内核API KAT：AES ECB/CBC/XTS各key长度加解密和7种哈希共23任务，独立主机oracle、IRQ+23/fallback0；18组边界共14硬件/14软件回退/2空哈希，分别核对数据与真实计数。保留原生AF_ALG限制1 |
| CPU / RAM / KVM | 8个CPU分别AES/SHA256已知答案；1GB memtester完整一轮448.068秒；8个物理CPU各实际运行ARM64客体指令并MMIO输出42；PMU计数和little DVFS下调/恢复 |
| DMA | 3个控制器当前20个可分配memcpy通道，各1000次32KB数据全校验，共20000次；I2S占用2通道，不把已占用或非memcpy通道计为漏测 |
| CAN/CAN-FD | 两控制器硬件内部回环，区分硬件RX与TX echo；经典CAN及64字节BRS 3Mbps各16帧、错误0，接口恢复DOWN；CAN时钟198MHz低于驱动记载的300MHz erratum5条件，未提高时钟，外部总线未连接 |
| 存储 / OTP / SPI | 256MiB普通文件fsync、O_DIRECT读取哈希及删除；OTP64字节和SPI-NOR4KB只读，内容未导出；没有擦写分区/OTP/引导固件 |
| ADC / 温控 / RNG | SARADC8通道各8次范围检查；各温度传感器、冷却绑定与阈值；rockchip-rng原生驱动实际读1024字节、5秒上限，不宣称熵认证/外部精度校准 |
| RTC | 6.12 #14三次、7.3五次清醒状态真实整分钟闹钟，AF硬件IRQ及字符事件0x1a0，目标分钟准确；测试中未改时钟。实际睡眠唤醒独立记录，电池保持未测 |
| 板载音频 ES8388 | I2C+I2S1@fe480000；48kHz/S16LE/双声道零播放，RUNNING时硬件指针推进、24次DMA IRQ、12.288MHz MCLK；无环境录音，无模拟音质结论 |
| 以太网 / PHC | 双向各64MiB不同模式数据SHA256一致；5秒iperf分别941.190/941.015Mbps、0重传，网卡错误/丢包计数不增加；PHC可读且相对单调时钟正常推进，无校时操作 |
| PM 回调 | freezer→devices→platform→processors→core五级返回，日志中回调返回0，7个副核下线/恢复；core日志明确timekeeping暂停5.005秒，monotonic差值排除睡眠时间；之后GPU/三NPU/HEVC/RGA数值复测通过 |

300秒混合实际运行 **302.927秒 PASS**：49,680次三核NPU推理、5,796次硬件密码任务，RGA4,428任务，Vulkan346、OpenCL119、HEVC291、Main10 227批，H264/HEVC编码各127批；最高49.923°C，cyclictest本次观测最大7μs。频率上限、750mV低NPU OPP和温控保护保持，不据此承诺最高频/实时性上界/长期可靠性。

## 已查实并修复的问题

- NPU组合IOMMU的四bank依赖NPUTOP/NPU1/NPU2三个电源域；真实多PD依赖修复先恢复时的外部abort。probe期间内核持有supplier引用，初始同步关电会超时；现用已有延迟worker释放初始引用，实际空闲NPU和provider均suspended，保留MMU停止前不关NPU电源的保护。
- 7.3 VDEC端遗留控件name导致原生核心不填写复合类型，HEVC短期RPS被识别成4字节整数。移除backport-only name后原生80字节元素/数组验证正确，模块 `7.3-hw5-native-layout2`，完整像素测试通过。
- RGA和MPP不能用iommu_set_fault_handler覆盖原生DMA cookie。本轮编码实际触发MPP WARN，改成独立provider atomic notifier、raw锁保护活跃设备/IRQ生命周期、同步注销和真实错误返回，未屏蔽原生日志/ACK。正常DDR路径通过；固定IOVA SRAM路径显式EOPNOTSUPP，未做物理故障注入。
- RTC原生hym8563 IRQ成功ACK真实AF后缺少rtc_update_irq通知，导致有硬件IRQ但用户收不到事件。6.12 #14和7.3真实分钟测试验证修复。未热解绑原驱动，避免非托管clk/provider留下悬空引用。
- 7.3 Crypto旧测试失败分别来自漏编真实统计和原生AF_ALG访问策略。加回实际统计；保持限制1，固定向量测试直接走内核crypto API，并逐项确认driver身份和真实硬件计数。[7.3原生策略说明](https://www.kernel.org/doc/html/next/admin-guide/sysctl/crypto.html)。
- 板级音频仅合并官方7.3 ES8388/I2S1与供应/引脚引用；37项DT属性精确审核，未改变CPU/NPU/电压/温控/网络/保留内存。

此前6.12 PM“设备卡死”的说法由板端持久文件纠正：实际5.268秒返回，主机直连profile为autoconnect=no造成链路恢复后失联。已启用自动重连，随后6.12及7.3 PM回调复测通过。IEP首次脚本找不到输出是MPP工具截断长路径；短路径数值+IRQ复测通过。CAN-FD首次脚本旧模块名检查失败发生在触发硬件前；原生7.3模块名重新验证通过。密码多SG每描述符可中断，修正测试的“一请求一IRQ”错误假设，未放宽数据oracle或硬件/回退计数。

## 版本和可复现性

2026-10-29重新查询：[kernel.org](https://www.kernel.org/)最新mainline7.3，stable7.2.13，6.12分支LTS6.12.114。当前采用mainline7.3，GPU/原生设备驱动随此内核；不能将vendor适配模块称为主线原生驱动。

| 组件 | 当前固定来源 |
|---|---|
| RKNN | 官方2.5.0，master `2c723177a94fac65cbc036d722907ddbc91980cf`；[官方README当前版本](https://github.com/airockchip/rknn-toolkit2)；RKNPU0.9.8官方源加公开记录的主线适配 |
| librga | 官方1.10.6_[3]，main `2b32edcb97b601b25683e2941d888c8515da6d55`；[官方适配说明](https://github.com/airockchip/librga)建议内核1.3.13及以上，当前1.3.13加已验证修正 |
| MPP用户态 | 官方develop `7916c3cc000fefc0bdf96636b7d54fe174724f44`，2026-10-28提交；最新发布tag1.1.0，develop比其更新，不能称新正式发布版 |
| GPU用户态/固件 | Mesa/Rusticl26.2.5、Vulkanloader1.4.363隔离安装；官方linux-firmware CSF1.5文件SHA256 a27847ea11f8efb3136340c3ba8aab413ae25145eeb4a7f64ff5edd829a2405b |
| 外部模块 | 五个实际加载文件SHA见 recovery/manifest.json；当前NPU fa49f310…、RGA cf0ca3b5…、MPP e7470b81…、Crypto7af29ad0…、VDEC9c10c890… |

八个内核源文件补丁零fuzz回放逐字一致；五个发布组件在干净副本里用真实7.3 Module.symvers重新编译链接通过；15139个内核导出CRC与同配置基础构建一致。`build.sh`固定-j2，源目录和补丁均在本包，源码/包文件SHA清单另附。没有伪造符号、空硬件操作或关闭错误保护。

## 恢复与边界

板端完整7.3快照：`/usr/local/lib/rk3588-hw5b3/accepted73`，3781文件、1127093722内容字节，含Image/DT/initrd/全部模块、精确加载门槛、服务、固件和隔离GPU/NPU/RGA/MPP/GStreamer库/Python。主机归档 `accepted73-complete-stack.tgz` 393826412字节，SHA256 `2d2bfdb0894fe7476be0c2c3bbe2315862d613bba34ff2059ed12bbf192c6abe`，每个成员内容哈希独立核对。该快照覆盖已安装测试栈，不是整个操作系统或用户数据镜像。

`sudo /usr/local/lib/rk3588-hw5b3/restore-current73.py --check-only`检查全部快照；去掉参数恢复该栈并选择下一次普通启动，不热卸载、不自动重启。6.12完整回退为 `sudo /usr/local/lib/rk3588-rtc14/restore-current14.py`，已多次实际执行并普通重启通过；原#13快照仍独立保留。

仍不能记为通过：RGA通用放大精确采样契约和默认compact10bit像素/字节步幅契约；MobileNetV2原始atol0.01+rtol0.02的FP32参考中149/774两项超阈值，三核1000输出逐位一致/最大差0.019024/Top1都446，主机官方模拟器此前复现，不能把FP16精度问题伪装成驱动已修复；共享电源/IOMMU下多物理视频/RGA核同时调度；IEP运动画质；未实现的SM4/RSA硬件后端；最大频率、完整CTS与长期老化。

目前只接电源、直连网线和串口。HDMI/DP/DSI显示、CSI摄像头/ISP端到端、外部USB/PCIe/NVMe、外部CAN/EtherCAT、模拟音频环回、RTC备用电池保持缺实物条件。看门狗无可靠停止条件未打开；没有写SPI引导、OTP、裸分区或提高电压/温控上限。OP-TEE/TFA引导接口问题未通过盲刷启动固件解决。

## 最新收尾状态

两次实际PSCI深睡眠均由RTC在目标分钟唤醒：26.777秒和54.085秒，硬件IRQ各+1、事件0x1a0、启动ID不变。首次唤醒后GPU/三NPU/HEVC/RGA/Crypto23KAT和音频零播放复测通过。每次返回后均已实际执行完整7.3快照检查与启动选择；最终普通重启boot `6ec5bcfe-dbf2-47c4-be10-58533abf3175`，服务active、taint4096、pm_test=none，GPU/三NPU/HEVC/RGA/Crypto23KAT、音频零播放及RTC真实分钟事件全部通过。五个已加载模块的ELF GNU build ID与文件逐字一致；空闲NPU及IOMMU均suspended。当前默认保留此7.3配置，试验回退定时器已禁用。

最终内核/模块安装包：原始目录 `final-install73b3.tgz`，758文件、67103354字节，SHA256 `0c96547e21ece41a425d6e968c2c5cbb6198bcd86d655383707adb7c7055891e`，归档每个成员已逐项核对。`install73b3.tgz` 是保留的早期trial3，不是最终包。所有固件/用户库的完整恢复包另见上文。
