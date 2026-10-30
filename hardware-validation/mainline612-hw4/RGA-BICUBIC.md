# RGA3 Bicubic：修正参考方法后的实测

2026-10-28，#12 内核的独立诊断启动 `4c36582f-936e-48bd-9515-59dfb67a1b32`。诊断 RGA3 SHA256 `7f9237e6ed7474359b2cede11bc732bc711a3a52bb2d4a38c0bad619ff8adce3`；正式模块仍为 `ca877c61…`，测试后经普通重启恢复，没有将诊断模块作为正式配置。

[Rockchip 官方 API 指南](https://github.com/airockchip/librga/blob/main/docs/Rockchip_Developer_Guide_RGA_EN.md)的 Design Index 明确区分 RGA3 放大 Bicubic、缩小 Average；imresize 也要求按硬件支持选择算法。Rockchip RK3588 TRM V1.0-Part2 第702页 §5.2.6、719页 §5.5.2 进一步说明 SYS_CTRL bits10:9 为 Precise/Spline/Catrom/Mitchell，默认值0即 Precise。原始PDF镜像、SHA256及采样图核对在证据目录的 `trm-github-provenance.json`。不随源包再分发完整手册。

因此，旧测试用 half-pixel 双线性参考、容差1来判定梯度放大有错，并不是充分依据。那份差值和二进制仍保留为观察记录，不删除也不改成通过。上游驱动作者也在[原始测试报告](https://lists.infradead.org/pipermail/linux-arm-kernel/2026-May/1129968.html)中观察到约两个目的像素的位移，vendor+librga 同样存在；这提供独立旁证，不直接定义本板API的完整采样契约。

## 新的实物对照

每次只启用 core0，logic-force bit2保持清除、帧尾自动复位保留、原生IOMMU和DMA同步/错误检查不变。新增root-only诊断参数只选择手册规定的四种BIC模式；不提高电压或频率，不改热阈值。128×128输入，分别输出256×128、128×256、256×256、192×192、384×384；常量、x/y ramp、单点脉冲、阶跃、棋盘、固定种子随机图，分别请求 LINEAR/CUBIC，各重复3次。

| 模式 | 硬件任务 | 完整性失败 | LINEAR/CUBIC输出对 |
| --- | ---: | ---: | --- |
| 0 Precise | 210 | 0 | 35/35逐字节相同 |
| 1 Spline | 210 | 0 | 35/35逐字节相同 |
| 2 Catrom | 210 | 0 | 35/35逐字节相同 |
| 3 Mitchell | 210 | 0 | 35/35逐字节相同 |

840次真实FRM_DONE、CMD-only=0、other=0。每次确认IRQ+1、源数据及源尾部哨兵未变、目的尾部哨兵未变、alpha保持255、常量值精确、相同输入重复输出相同。四种模式的随机输出确实不同；不能把每种模式内的 LINEAR/CUBIC相同解读为BIC寄存器无效。参数在finally中恢复，频率/热阈值前后一致，无新增RGA timeout/IOMMU fault/WARN。

这证明当前驱动/硬件组合的实际滤波由BIC模式决定；旧用户态请求LINEAR并不能使RGA3进行双线性放大。它也区分了稳定的滤波/采样差异与此前已修正的间歇坏像素。

## 几何与系数分析的边界

标准CPU曲线与固定点factor进行候选比较。2倍随机图中，Spline/Catrom/Mitchell最接近对应标准核；Precise最接近Keys A=-0.75假设，均倾向 `destination*driver_factor-1` 的源坐标模型。该结论来自候选模型和实际数据，属于推断；手册未提供完整的系数表、舍入、边缘约定，不能将拟合参数改名为官方定义。

相应模型仍有残差。例如2倍随机图，逐阶段截断模型的最大差为Precise4、Catrom4、Mitchell3，Spline候选最大差3；不同的舍入/阶段饱和处理还会显著影响随机极值。不能把这些差异简单放宽容差后算通过。旧线性梯度本身也不能区分不同Bicubic核，仅能作为采样位置线索。

**正式配置继续拒绝全部放大，状态为“精确Bicubic采样/量化契约未验收”，不是“已证实第二个驱动损坏”。** 支持的拷贝、旋转、翻转、缩小、颜色转换、异步fence、GUP和混合照常可用。强制逻辑时钟导致的随机坏像素结论仍有独立两核A/B/A/B的25/2400对0/14000数据支持，见 `RGA-ROOT-CAUSE.md`。

复现源码 `tests/rga-bicubic-characterize.cpp`、`tests/rga-bicubic-modes.py`、分析 `tests/analyze-rga-bicubic.py`；可选诊断补丁 `patches/rga3-bicubic-diagnostic-only.patch` 不参与默认构建。结果在 `results/panthor/bicubic-*.json`，所有输入/实际输出和哈希在原始证据目录 `rga-gpu-repair-20261028-2220/bicubic-raw/`。分析输出明确带 `not_acceptance` / `geometry_qualified=false`，数据完整性通过不等同几何资格通过。
