# RKNN 接通、驱动版本与真机结果

> **04:17最新：此前普通回退已恢复并确认#13。随后`pm_test=devices`测试后SSH/ICMP失联；freezer和941/940Mbps网络测试通过，RTC硬件IRQ已证明但缺用户态事件，修正仅构建未部署。当前以ALL-DRIVERS-STATUS.md开头新增记录和current-state.json为准；不要盲目重复睡眠测试。**

> 2026-10-29后续：本文件主体为前次#13 RKNN验收历史。新固件CSF1.5、完整VDEC7.3回移、RGA策略修正及MPP7916已经在6.12实测；随后7.3整核试验发生NPU IOMMU恢复异常，已选择回退#13但普通重启卡在关机。最新状态以[ALL-DRIVERS-STATUS.md](ALL-DRIVERS-STATUS.md)为准，不能把7.3候选当作当前可用配置。

2026-10-29。默认启动已切换到 RKNN/RKNPU。C API、Python API、三核独立及并发推理、FP16/INT8 MatMul、外部 DMA 缓冲区导入均有真实中断和数据对照。**MobileNetV2 的严格 FP32 对照仍有精度限制，RGA 通用放大仍未验收，均不记为通过。**

## 当前版本与来源

| 组件 | 当前值与依据 |
| --- | --- |
| RKNN-Toolkit2 / runtime / Lite2 | **2.5.0**；维护仓库 [airockchip/rknn-toolkit2](https://github.com/airockchip/rknn-toolkit2/tree/2c723177a94fac65cbc036d722907ddbc91980cf)，旧 rockchip-linux/rknpu2 已声明迁移。板端 API 返回 `2.5.0 (74ea630ce8@2026-09-30T09:41:17)` |
| RKNPU 内核驱动 | 官方当前 **0.9.8**，[develop-6.12](https://github.com/rockchip-linux/kernel/tree/470f9dccbdc42e7b8a824d0a5c5640a10e9457d2/drivers/rknpu)；当前 develop-6.1 也为0.9.8。已记录本地主线兼容改动，不能当作未修改 BSP 模块 |
| GPU GLES / Vulkan | **Mesa26.2.5-1**，独立完整 GLIBC2.43/LLVM22 依赖；Vulkan loader1.4.363，硬件报告API1.4.354；原OpenCL Rusticl26.2.5保留 |
| RGA 用户态 / 内核 | 官方 [librga1.10.6](https://github.com/airockchip/librga/tree/2b32edcb97b601b25683e2941d888c8515da6d55)，运行时 `1.10.6_[3]`；内核1.3.13，保留已验收时钟修正和放大保护，官方6.12/6.1版本头均已核对 |
| 内核 | `6.12.114-hw4 #13 SMP PREEMPT_RT Thu Oct 29 00:17:29 CST 2026`；当前6.12 LTS基线，保留四项Panthor修正。未宣称移植Linux7.3的全部驱动 |
| MPP / GStreamer等 | 后续已升级MPP develop7916c3cc（比发布1.1.0多64提交），独立prefix，实际编解码/JPEG/IEP验证通过，见最新报告；GStreamer1.28.8 crop-v3保留 |

版本核对快照、固定提交、下载 SHA256、Debian Packages 对照在 `results/rknn-latest/`。系统 GLIBC/Mesa/Python 库未覆盖，新库通过独立入口使用。NPU/GPU/RGA目前均处于原保守频率范围，大核1.2GHz上限不改，NPU100/200MHz@750mV。

## 最终启动身份

- boot ID：`c3216884-1bb9-4394-af2c-847e6c1dfeaf`，五项服务自启 active，taint4096仅树外模块位。
- Image：`vmlinuz-6.12.114-hw4-rknn13`，SHA256 `2577c0f6c4ef7aab0328cf571e69f4854abf7265dcfd5084e8e3a0f5e2b01b98`。
- DTB：`dtb-6.12.114-hw4-rknn13/rockchip/rk3588s-orangepi-5.dtb`，SHA256 `18c2805fec1fd3d73f2a057ac87b1e5d09227d516ea603015bfb1d6072d76d5d`。
- RKNPU模块：SHA256 `9acb351333a9447f21b8ebaade97de5a7c15990cb240ae8d80039086df7690b8`，srcversion `86976170F7DAEED3C4082D3`。
- DT逐属性对照确认仅修改NPU、其IOMMU、供电引用和温控绑定；MAC、网络、其他外设配置相同。原始四个启动文件仍保持原SHA256。

## 已验证的范围

| 测试 | 结果 |
| --- | --- |
| C API / Python Lite / FP16 MatMul | 每核分别30/20/20次；IRQ分别仅增长在目标核；Conv/Relu/GAP/FC模型最大绝对误差0.000459075 |
| 三个独立上下文并发 | 每核100次，三个核心真实IRQ均增长，CPU参考比较通过 |
| INT8×INT8→INT32 | 每核50次×512输出，**整数全部精确一致**，指定核IRQ各+50 |
| 外部 DMA-HEAP / PRIME 导入 | A/B/C均来自外部dma-buf，两种B布局×三个核心×两组变动输入×10次；NAN预填被实际结果覆盖，显式CPU/DMA缓存同步，最大绝对误差约2.2e-6 |
| 异常输入 / 清理 | 24项拒绝，包含跨文件/非法对象cookie、溢出范围、非零域、无效输入fence；IRQ增量0，之后正常计算通过 |
| 运行时PM | 5轮空闲/恢复，NPU与IOMMU均进入suspended；供电轨原DT always-on属性保留，未把它写成整机或物理电源断电测试 |
| 自动温控 | 只临时降低被动阈值至36°C，三个核心在实际100MHz运算通过；最终恢复75°C被动/115°C临界和200MHz |
| 空闲局部复位 | 最终模块3轮NPU局部复位，每轮后3核各10次FP16运算通过；调用真实IOMMU停止/恢复，无整机强制复位 |
| GPU隔离负载 | 303.457秒，Vulkan4193/OpenCL1012，RGA IRQ增量0、无新增错误，最高47.153°C、RT7µs。此项使用同一#13 Image及前一NPU模块，NPU未提交任务，不与最终混合时长累加 |
| 最终混合负载 | 302.638秒；RGA431×12、Vulkan504、OpenCL135、RKNN613批（三进程各30次）、Crypto128、HEVC351、Main10 281、H264/HEVC编码153/156；无新增内核错误，最高48.076°C、RT6µs，限频及热阈值保持 |
| 组合回归 | GLES像素、RGA新库拷贝/旋转、编码/JPEG、IEP2、AV1、HEVC/Main10、加密、Vulkan、RNG通过；20秒RT最大6µs |

源码补丁零fuzz回放的26个RKNPU文件逐字一致；从发布目录独立重编译通过。执行代码、数据和运行时重定位一致，ELF全文件SHA差异仅为源路径字符串、调试/符号元数据及派生build ID，证据为 `source-proof.json`。938个新增/更新安装文件逐一核对通过。

## 定位与修复的依据

1. Rocket使用不同的accel/Teflon接口。为运行官方RKNN，设备树将三核交给一个RKNPU设备，四个MMU和六路MMU时钟由真实主线provider管理；两个驱动不同时占用硬件。
2. BSP依赖私有OPP/monitor接口。移植改用真实通用OPP/regulator/devfreq/thermal，OPP严格限定100/200MHz及750mV；初始化失败向上返回，供电失败按已成功步骤回退。
3. BSP GKI域切换会返回成功而保留域0。当前配置明确只支持真实默认域0，非零域返回错误；没有域别名或私有结构体布局写入。SRAM/NBUF不暴露分配。
4. 复核并修复用户对象cookie直接解引用、task边界、domain引用计数、fence错误清理、原始SG项数的缓存同步、PRIME导入连续IOVA检查。主线默认域detach/attach可不重置硬件，因此复位改为真实provider的disable/enable，并传播错误；失败后拒绝新任务。
5. 附加DMA测试最初先绑定B再写数据，结果全零。**同一模块533f4c92、同一启动**只把绑定移到写入/同步之后，正常B布局与原生B布局均正确；官方[示例](https://github.com/airockchip/rknn-toolkit2/blob/2c723177a94fac65cbc036d722907ddbc91980cf/rknpu2/examples/rknn_matmul_api_demo/src/rknn_matmul_api_demo.cpp)同样先填充再绑定。失败代码/日志保留，容差未改变。该现象归于测试/API使用时序，不能归咎IOMMU驱动。

## 保留的限制

**MobileNetV2严格逐元素FP32对照未通过。** 完整224×224模型在三个核的1000个输出逐位相同，Top-1均为446，与CPU一致；最大绝对差0.019024，预先声明的 `atol0.01 + rtol0.02` 下2/1000项超阈值。纯主机官方模拟器也复现严格阈值失败，关闭常规优化未消除。该精度差至少存在于转换/FP16模拟链路；未放宽容差、未以Top-1替代逐元素通过、未把它写成已修复的驱动问题。随机固定输入不代表数据集准确率。

RGA仍拒绝通用放大，精确采样契约未验收；时钟随机坏像素修正及已有copy/rotate/缩小等范围保留。NPU的非零私有IOMMU域、SRAM/NBUF、最高频性能、24h老化、真实故障注入后的恢复不计入通过。外部CAN/EtherCAT/显示/摄像头/RTC电池等条件沿用主README。

## 使用与恢复

板端Python：`with-rknn python3 your_app.py`。C编译使用 `pkg-config --cflags --libs rknn`，已指向2.5.0头文件、库和rpath。示例与参考数据位于 `/home/orangepi/rknn250-iso/tests/`。

GPU使用 `with-panthor python3 your_gpu_app.py`、`with-panvk /absolute/path/to/app`；超时包装应放在外面，例如 `timeout 30 with-panthor python3 app.py`，保证匹配的新loader直接运行目标进程。OpenCL继续使用 `with-rusticl`。RGA新库入口为 `with-rga`，应用应配套使用 `/home/orangepi/rga1106-iso/include/` 的1.10.6头文件。

当前恢复：`sudo /usr/local/lib/rk3588-rknn-hw4/restore-accepted-rknn.sh --check-only`；去掉检查参数选择当前组合的下次启动。

恢复旧Rocket/#12：`sudo /usr/local/lib/rk3588-rknn-hw4/restore-pre-rknn.sh`，随后普通重启。两者都保留准确哈希绑定，不热卸载或自行重启。原#12 `restore-accepted-extended.sh`仍保留。

后续子代理只通过 **`source /home/zyi/zcode.sh`** 新会话启动。模型名使用该入口服务公布的 `glm-5.3-flash`（按服务模型列表使用名称，不附加`[1m]`），用户脚本未修改。两次用户态准备遇到429并发限制，协调端完成剩余工作；端口草稿达到回合上限，未将其兼容空返回直接部署。构建、源审查和全部真机验收由主协调核实，旧DeepSeek/GLM会话未续用。
