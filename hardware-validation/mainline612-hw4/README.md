> 2026-10-29 当前状态：本轮已经部署并验证 Linux7.3 #3，两次实际RTC深睡眠和最终普通重启均通过，重启后GPU/三NPU/RGA/HEVC/Crypto/音频/RTC复测通过。统一最新结论见 [../mainline73-hw5b3/CURRENT-VALIDATION.md](../mainline73-hw5b3/CURRENT-VALIDATION.md)。旧子代理已停用。6.12最新恢复是 [rtc14-profile/README.md](rtc14-profile/README.md) 的RTC修正版#14。下文为保留的6.12历史源码/测试说明，其中即时启动状态已被最新报告覆盖。

# Orange Pi 5 / RK3588S 底层真机验收

> **04:17最新：此前普通回退已恢复并确认#13。随后`pm_test=devices`测试后SSH/ICMP失联；freezer和941/940Mbps网络测试通过，RTC硬件IRQ已证明但缺用户态事件，修正仅构建未部署。当前以ALL-DRIVERS-STATUS.md开头新增记录和current-state.json为准；不要盲目重复睡眠测试。**

**当前状态：#13回退已恢复并完成数值回归；随后pm_test devices测试后SSH/ICMP失联，需先恢复并诊断PM。** 本轮驱动更新、RGA新增修正、内存/DMA/CAN/网络实测及待验证7.3修正版见 [ALL-DRIVERS-STATUS.md](ALL-DRIVERS-STATUS.md)。不能将7.3编译通过记为硬件验收。

2026-10-27 至 29，最后通过的配置为 `6.12.114-hw4 #13 PREEMPT_RT`。本目录保存移植源码、配置、补丁、复现程序和结果副本。完整原始证据在 `/home/zyi/Desktop/orangepi5-build/output/completion-20261027-205839/`，本轮证据在其 `all-drivers-20261029-014524/`，前次RKNN证据在 `rknn-latest-20261028-235550/`（前一轮为 `rga-gpu-repair-20261028-2220/`），更早扩展在 `remaining-20261028/`。

**下表中的通过均有运算结果或传输数据校验；整颗 SoC 的全部功能并未通过验收。** RGA3 随机坏像素已定位为强制逻辑时钟位触发，并采用 Armbian 修正；通用放大仍因采样相位未验收而禁止，详见 [RGA-ROOT-CAUSE.md](RGA-ROOT-CAUSE.md)。Panthor GPU 超时已独立复现并对应到上游计时竞态修正，#12隔离/混合/组合回归通过，详见 [GPU-ROOT-CAUSE.md](GPU-ROOT-CAUSE.md)。RGA参考算法已纠正，四模式840次完整性通过，精确采样契约仍未验收，见 [RGA-BICUBIC.md](RGA-BICUBIC.md)。没有外部设备的接口，以及尚未完成的多物理核调度，不计入通过。

最新RKNN/API、驱动版本及完整证据见 [RKNN-LATEST-STATUS.md](RKNN-LATEST-STATUS.md)。默认NPU已切换RKNPU/RKNN2.5.0，Rocket保留在回退配置；MobileNetV2严格FP32阈值仍有2项输出未通过。

## 最后通过并已选择用于下次启动的配置

| 项目 | 值 |
| --- | --- |
| 板端 / 主机直连 | `orangepi@10.0.0.2` / `10.0.0.1/30` |
| 内核 | `6.12.114-hw4 #13 SMP PREEMPT_RT Thu Oct 29 00:17:29 CST 2026` |
| `/boot/Image` | `vmlinuz-6.12.114-hw4-rknn13`，SHA256 `2577c0f6c4ef7aab0328cf571e69f4854abf7265dcfd5084e8e3a0f5e2b01b98` |
| `/boot/dtb` | `dtb-6.12.114-hw4-rknn13`，DTB SHA256 `18c2805fec1fd3d73f2a057ac87b1e5d09227d516ea603015bfb1d6072d76d5d` |
| `/boot/uInitrd` | `uInitrd-6.12.114-hw4-gpufw-current`，SHA256 `c06180453fe6673e758d6ac80efb4578f1ce5f0102423a2daef0e1dfa7c5071f` |
| 最后通过的 boot ID | `19d7f3a1-25d7-4229-90a0-54ff17c7cf60`；当前处于失败7.3试验后的关机阶段 |
| MPP / VDPU381 / RGA3 模块 SHA256 | `940b5a51…` / `d04152d8…` / `db930be1…`，完整值见结果清单 |
| 服务 | `rk3588-rknn-hw4`、`rk3588-extra-hw4`、`rk3588-mpp-hw4`、`rk3588-rga3-hw4`、`rk3588-tested-cpu-hw4` |
| 频率范围 | 大核维持原有 1.2GHz 上限；RGA/视频核心请求 200MHz、实测约 198MHz；NPU 200MHz |

DTB 从板上原始 DTB 派生，保留 MAC、引脚、供电和网络。原始 Image/initrd/DTB/`orangepiEnv.txt` 四个文件未覆盖。未写 SPI、引导程序、OTP 或分区；未提高电压、关闭热保护或触发强制复位。已通过的6.12验收时内核 taint4096仅树外模块位；失败7.3试验taint4752单列，不属于通过。

历史#12普通重启后四服务自启，1374个文件身份通过，正式RGA模块无诊断参数、无验证进程残留。最终#12单独GPU负载303.735秒通过（Vulkan5517/OpenCL1016，RGA IRQ增量0）；另一普通启动的302.16秒混合负载通过（RGA480×12、Vulkan606、OpenCL111、NPU25批、Crypto121、HEVC367、Main10304、H264/HEVC编码155/160），最高54.538°C、RT7µs。组合回归GLES/NPU/Crypto/编码/JPEG/RGA/IEP2/AV1/HEVC/Main10/Vulkan/RNG全部通过，20秒RT5µs。三修正#11的303/601秒结果单列，不能累加为最终版本单次持续时间。

下表保存各版本已完成的功能范围，部分为#10历史验收，不表示全部在#12重新完整执行；本次#12实际范围和限制以上述结果及 `results/panthor/acceptance.json` 为准。

## 实际测试范围

| 功能 | 已完成的数据校验 | 限制 |
| --- | --- | --- |
| CPU / ARMv8 扩展 | CPU0–7 固定亲和性 AES128/SHA256 已知答案；8 核 `stress-ng --verify` | 保留原频率上限，不代表最高频验证 |
| GPU GLES | Mali-G610、Panthor，64×64 FBO 三角形像素回读，1352 红像素 | 离屏，未接显示器 |
| GPU Vulkan | 计算着色器 1024 个 uint32 精确；离屏图形 4096 个 RGBA 像素全部符合 CPU 三角形参考，job IRQ +27 | 无窗口呈现、无一致性或性能结论 |
| GPU OpenCL | Rusticl 26.2.5，整数/浮点各 65536 项、局部内存 barrier/reduction 1024 组、RGBA8 图像 12288 像素均精确；GPU/job IRQ 实际增长 | 队列 profiling 不可用；存在 upstream libclc 非 Mesa fork 警告，未做 CTS |
| NPU RKNN（当前） | 2.5.0 C/Python、三核并发、FP16与INT8 MatMul、外部dma-buf、错误路径及局部复位通过 | MobileNetV2严格FP32精度限制，域0、100/200MHz，见专项报告 |
| NPU Rocket（三核历史回退） | Rocket/Teflon，29 个加速测试含完整 MobileNet；三进程各 10 次推理、三核实际 IRQ 增长，模型最大差 4、声明容差 6 | TFLite 部分算子仍由 CPU 执行；不是 RKNN API，也不代表峰值性能 |
| RGA3 两物理核分别测试 | 基本拷贝/90°旋转精确；扩展翻转、180/270°旋转、RGBA→BGRA、FD/GUP 输入输出、真实异步 fence、常量/梯度缩小、NV12 拷贝、混合；每核两进程×50 轮，1200 个支持任务全通过 | 梯度缩小/混合容差 1，其余精确；每次启动只启用一个物理核；**全部放大被禁止**，fill 明确不支持 |
| RGA2 | 原生驱动 XR24 64×48 拷贝/90°旋转字节精确，与 RGA3 共存 | 小图功能范围 |
| IEP2 | I5O2 静止场：三帧 NV12 得到两帧，36864 字节与非恒定列参考精确，IRQ +1；I1O1T 错误返回、IRQ 0、无输出，之后正常任务通过 | 运动场质量、场序和扩展模式未验收；I1O1T 不支持 |
| Hantro JPEG 编码 | 四个物理核分别独立测试，NV12M 128×96，Y 最大差 1、MSE 0.508，四象限色度精确，各核 IRQ +1 | 保留单核 guard，不支持四核同时调度 |
| H264 / HEVC 编码 | 两物理核分别验证 I/P/P；core0 扩展到 1920×1080、30 帧、GOP12、3 个 I 帧，QP10，逐帧逐平面 MSE 最大 0.02643 / 0.04299（门槛 25），IRQ 各 +30 | 不声明 1080p30 实时吞吐；不同物理核共享域并发尚未实现 |
| 编码器温控 | 两物理核分别由真实温区触发降至 100MHz，编码质量通过，恢复后约 198MHz | 测试临时降低被动阈值再恢复；115°C 临界值不改，非高温老化 |
| 专用 JPEG 解码 | 128×96 三次精确、含真实 autosuspend/resume；新增 JPEG420 640×480/1536×1024、422/444 640×480，Y/Cb/Cr 最大差 1、MSE <0.02，各 IRQ +1 | Progressive 在用户态解析器拒绝、IRQ 0、输出 0；原测试 CLI 此时返回 0，不能仅凭退出码判断解码成功 |
| AV1 / VP8 / MPEG2 解码 | AV1、VP8 各 3 帧字节精确；MPEG2 最大差 1、均值差 0.00467 | 小尺寸，MPEG2 容许标准 IDCT 舍入 |
| H264 解码 | Hantro 和 VDPU381 均完成 1920×1080、30 帧含 I/P/B，全部字节与 CPU 相同，IRQ 各 +30 | 8bit；非吞吐测试 |
| HEVC 解码 | 两物理核分别验证 30 帧 I/P/B；core0 扩展 1080p、12 帧精确，IRQ +12 | VDPU381 表中仅 H264/HEVC；没有 VP9 后端 |
| HEVC Main10 | 两物理核分别完成 640×360、12 帧、全 10bit 字节精确；小尺寸 128×96 也通过 | 4:2:0；4:2:2 在 SPS 检查阶段拒绝、IRQ 0，未取消上游 guard |
| 非零裁剪偏移 | Hantro/VDPU381 H264、HEVC、Main10 与 CPU 活跃采样逐字节一致；Main10 包含 x=2/8、宽 622/624 和色度行对齐 | 使用独立 crop-v3 插件；CPU 可读表面，非零偏移的 DMA_DRM 输出明确拒绝 |
| CryptoV2 | AES ECB/CBC 128/192/256、XTS 128/256 加解密，MD5/SHA1/224/256/384/512/SM3；18 个边界测试分清硬件/fallback；新增 8 进程并发 184 请求、IRQ +184、零 fallback、全部 CPU 精确 | 来源为上游 v3 提案；不宣称 SM4/RSA 已有硬件后端 |
| RNG | 选择 `rk3588-rng`，实读 65536 字节 | 基本统计，不是随机性认证 |
| DMA | 三组 PL330、九个实际通道，各 1000 次 64KiB 随机偏移拷贝，9000 次完整验证、零失败；同时运行 1GiB memtester | 诊断模块测试后卸载 |
| 内存 | 1GiB 锁页 `memtester` 一完整轮，18 种测试通过 | 非全部 RAM 或长时老化 |
| SD | 256MiB 带不同块索引的普通文件，fsync 后对齐 `O_DIRECT` 读回 SHA256 一致，实际读扇区 +524288，临时文件已删除 | 不写裸分区，不是全容量/断电测试 |
| 以太网 | TCP 每方向 64MiB SHA256 精确；双向两流约各 0.92Gbps，错误/丢包计数 0 | 原生 stmmac、1Gbps 直连，不含 EtherCAT |
| CAN0 / CAN1 | 经典 1Mbps、FD 500kbps/3Mbps+BRS，各口 16 帧含标准/扩展 ID；排除本地 TX 回显，真实 RX/IRQ 各 +16、错误 0 | 内部环回，无外部收发链路；恢复端口 down |
| DVFS / 空闲 / 定时器 | 小核负载下上限降至 1008MHz 后恢复 1800MHz，原 governor/min/max 恢复；八核 arch_timer IRQ 和 idle 使用量增长 | 不做整机 suspend，不提高大核上限 |
| PMU / ADC / RTC / 只读存储 | 八核 CPU PMU、DDR 随 512MiB 拷贝计数增长；8 ADC 通道×8、7 温区；RTC 实际 I2C 读 IRQ +96；OTP/SPI NOR 分别只读 64/4096 字节 | ADC 未校准；RTC 无电池，不含断电保持；OTP/SPI 内容不导出 |

持续负载按实际版本分别记录，不能累加为最终版本的单次持续时间。此前#10的ca877c61组合首轮混合负载出现GPU超时，保存为失败；普通重启后302.269秒复测通过，最高49.923°C、RT最大5µs（不覆盖首轮失败）。1357个安装文件核对通过，当前无验证工作进程。详见 `results/clockfix/`。旧组合30分钟和两个5分钟结果保留在 `results/extended/`。上一组合 RGA `c92d9a34…` / VDPU381 `f1bfdb3a…` / crop-v3 完成 302.375 秒混合负载，最高 50.846°C、RT 最大 6µs；该#10组合20秒回归最大7µs。实际循环与限频/热阈值快照见 `results/followup/soak.json`，不等同24h或EtherCAT T1。

启动持久化核对发现手动限频未保存，普通重启后大核恢复默认 2.4GHz 上限；发行版 `/etc/default/cpufrequtils` 也设定 `MAX_SPEED=2400000`。新增 `cpu-profile/` 中的服务，在该启动配置之后恢复已测范围（小核上限 1.8GHz、大核 1.2GHz）；最初仅匹配#10，本轮精确更新为本机根UUID、#12及当前主启动槽，保留 governor、最低频率、温控及电压。已通过普通重启、四服务自启、组合回归和新一轮混合负载。热调频仍可把有效上限进一步降低。

检索前的后续排查、三类独立修复、3200次放大诊断及历史版本证据见 [RGA-FOLLOWUP.md](RGA-FOLLOWUP.md)。正式模块继续禁用所有放大；诊断补丁不参与默认构建。

## 本轮修复及运行环境

RGA3 的 GUP 导入使用真实页引用和 DMA 映射，设置平台 DMA max segment size，异步组件真实编入并使用 64bit fence context/sequence。增加 finishing 状态，保证旧任务清理/PM put 完成后再提交新任务。放大在多轮测试中出现间歇像素错误，填充 ROI、降低时钟、整表 TLB 刷新和保持供电均未消除，随后检索到 Armbian 撤销强制逻辑时钟的补丁，单比特 A/B/A/B 两核合计 A=25/2400 错、B=0/14000，已取消 LGC_CLK_ON。梯度放大的稳定采样差异仍未验收，在寄存器提交前继续拒绝全部放大，不能写成“所有放大已通过”。复位错误后仍拒绝新任务，未热卸载驱动。

GStreamer 的捕获池使用 coded 尺寸，CPU 输出需要 visible 尺寸，现保留 coded DPB、复制可见区域。补齐 H264 的 SPS 左/上偏移；NV15 通用转换器忽略横向裁剪，因此局部实现 packed 10bit ROI 拷贝，显式检查边界、步长、采样对齐。复制失败向上返回，修复 map/unmap/缓冲引用及转换器清理。完整差异是 `patches/gstreamer-1.28.8-visible-crop.patch`，三个文件已从记录的原始文件零 fuzz 回放并比对。H264 基类会在裁剪位置变化时先排空旧图像，再通知后端。另修复原生 VDPU381 的重复 SPS 写入：6.12 标准控制初始化会清除配置 flags，故在控制构造后设置 EXECUTE_ON_WRITE，让 S_FMT 后的同值 SPS 重新恢复格式约束；否则会误选 NV16_10LE40。新模块查询 flags 为 0x300，同会话 H264/HEVC 裁剪切换精确通过。

MPP 使用真实内核 IOMMU/PMU 操作，没有空接口替代。IEP 用户库修复参数/启动/等待错误传播，公共 ioctl 清理每条消息并返回首个错误。新 Main10 驱动在局部计算 NV15/NV20 布局，提供新 HEVC RPS 类型/数组/非法 flags 校验，不修改全局 V4L2 核心。内核桥接、各驱动及用户库完整差异在 `patches/`，来源见 `sources.json`。

系统 Mesa/GStreamer/Python/GLIBC 库未覆盖。板端调用入口：

```sh
with-panthor COMMAND     # GLES，mesa26-iso，匹配独立loader直接运行目标程序
with-panvk COMMAND       # Vulkan，mesa26-iso
with-rusticl COMMAND     # OpenCL，rusticl26-iso，命令范围内独立 loader/LLVM22
with-rknn COMMAND        # 当前RKNN2.5.0 C/Python环境
with-rga COMMAND         # 官方librga1.10.6
with-rocket COMMAND      # 仅旧Rocket回退启动：TFLite/Teflon环境
with-v4l2-crop COMMAND   # 修复版插件 v4l2-crop-v3-iso，复用独立 GStreamer1.28.8
with-v4l2-request COMMAND # 保留的原始独立 GStreamer 环境
with-mpp COMMAND         # 编码/JPEG，mpp-native-iso
with-iep2 COMMAND        # 错误传播修复后的 mpp-iep-iso
```

普通用户通过 render/video 组访问加速器。测试程序可能需要 root 读取 IRQ/debugfs 或操作接口，不要直接批量执行整个 `tests/`。

## 不计入完成的项目

| 项目 | 当前事实 / 验收条件 |
| --- | --- |
| GPU 混合负载 | 已回移有明确上游依据的计时修正，#12隔离303秒、另一启动混合302秒及组合回归通过；长期/CTS与故障复位注入未验收 |
| RGA3 放大 | 时钟位触发的随机坏像素已修正；旧双线性参考不适用Bicubic。四模式840次完整性通过，精确相位/量化仍未验收，保持禁止 |
| 视频/RGA/JPEG 多物理核同时调度 | 每个核分别通过不等于同时工作；共享 IOMMU 域、复位和电源协调尚未完成，保留单核 guard。同一物理核的多用户队列已在混合负载中验证 |
| IEP2 运动场、VP9、SM4/RSA | 当前后端/API 或质量测试范围未覆盖；不能用 CPU 回退冒充硬件通过 |
| HDMI/VOP、摄像头/ISP/RKCIF、音频 | 当前无外设/声音卡/显示链路；还涉及板级 DTS 与部分驱动准备，不能仅靠加载模块验收 |
| USB/PCIe/SDIO、外部 CAN/EtherCAT | USB 只见八个 root hub，无端点；PCIe 无设备，未做端到端传输；需要对应设备、收发器/从站 |
| 看门狗复位、RTC 断电、冷启动、睡眠恢复 | 未进行无人值守强制复位/断电；RTC 需备用电池。普通软件重启已多次通过 |
| 全容量/最高频/一致性/24h/实时 T1 | 本轮是有边界的功能和负载验收，不包含上述完整资格测试 |

EtherCAT 运行继续暂停：匹配 hw4 的 `ec_master.ko` / `ec_dwmac_rockchip.ko` 已构建安装，blacklist 保留，未加载；网口仍由原生 `rk_gmac-dwmac` 管理。

## 构建、回退和证据

`build-extras.sh`、`build-mpp.sh`、`build-rga3.sh`、`build-gstreamer-crop.sh` 只构建，不安装或重启。RGA 构建示例：

```sh
bash hardware-validation/mainline612-hw4/build-rga3.sh output/mainline612/linux-6.12.114
```

GStreamer 脚本使用已配置的 1.28.8 交叉构建目录；若其 `/usr/bin/python3` 缺少 Meson，设置 `MESON_PYTHONPATH` 指向现有 Meson 包目录。本轮为证据目录中的 `build-python-deps`。

以下`build-kernel-panthor.sh`保留为历史#12构建入口；当前#13另需`rknn/profile/iommu-rknpu.patch`及该目录记录的NPU配置/构建流程，完整回退以`all-drivers/restore-current-all.py`为准。顶层五个service和loader现已同步为#13，extra服务不会同时装载Rocket。

需要已构建、release 匹配且含符号表的内核；MPP 从 `vmlinux.symvers` 提取四个实际导出。内核完整配置为 `kernel.config`，先应用 `patches/kernel-6.12.114-hw4.patch`，再应用 `patches/kernel-panthor-timer-6.12.114.patch`。`build-kernel-panthor.sh` 校验原/新源码哈希，按-j2构建#12，不安装或重启。完整 RGA 源码在 `extra/rga3/`；vendor 差异零 fuzz 回放、所选源码独立构建均已检查。不宣称换路径/时间重新构建的二进制逐位相同，部署以精确 SHA256 为准。

当前使用 `/usr/local/lib/rk3588-rknn-hw4/restore-accepted-rknn.sh` 选择#13/RKNN组合；`restore-pre-rknn.sh`恢复旧#12/Rocket，支持检查后普通重启。原 `/usr/local/lib/rk3588-hw4/restore-accepted-extended.sh`（本地同名）保留为#12组合；立即前一#10组合使用 `restore-accepted-prepanthor.sh`，两者支持 `--check-only`，同时覆盖MPP service精确构建条件。历史板端 `remaining/restore-main-extended.sh` 是#10旧入口；更早#10组合用 `rga-followup/restore-before-followup.sh`（本地 `restore-accepted-predeepseek.sh`）；更早的旧完整组合需先运行 `remaining/rga3/restore-rga3-basic.sh`，再运行 `hevc-main10/restore-accepted-main10.sh`。`restore-baseline.sh` 校验根 UUID 和原四文件后恢复原启动链接。脚本均不热卸载或自行重启，切换后执行普通重启。旧 #8/仅编码/独立核配置保留，但使用前要按对应脚本恢复匹配模块，不能混用不同组合。

早期结果在 `results/extended/`，本轮追加结果在 `results/followup/`；最终汇总为 `results/FINAL-ACCEPTANCE.json`，安装文件清单为 `results/final-installed-sha256.txt`。原始证据保留早期失败和解析器错误，不覆盖成成功：RGA 放大失败、GStreamer 几何错误、CPU 解码裁剪对齐、JPEG 工具 planar/semiplanar 区别均单独记录。旧源包保存在证据目录的 `hardware-validation-hw4-main10-accepted-sources.tar.gz`。

旧子代理入口现已全部停用。当前模型续接及历史工作总结见 `SUBAGENT-HANDOFF.md`，当前7.3结果见相邻mainline73-hw5b3/CURRENT-VALIDATION.md。

原生 NV15 布局参见[内核文档](https://www.kernel.org/doc/html/latest/userspace-api/media/v4l/pixfmt-yuv-planar.html#nv15)；VDPU381/HEVC 上游工作见[作者说明](https://www.collabora.com/news-and-blog/news-and-events/rk3588-and-rk3576-video-decoders-support-merged-in-the-upstream-linux-kernel.html)。
