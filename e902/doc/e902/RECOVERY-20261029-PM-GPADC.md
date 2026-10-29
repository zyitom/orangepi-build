# Zero3W 重新上电后的 PM 分层复查及 GPADC 修复

2026-10-29，当前 Codex 直接执行。用户重新上电后 SSH 恢复，boot-ID
`97b2db1e-bd7f-4669-80e5-73d6f44225fe`，仍为 acl4 #9，GNU build-ID
`6287ca929d5ddc6a332d614578ec62d2911c7c31`。未操作 A7Z/OrangePi5、其他串口、原始介质或 SCP。

## 上次失联的日志与当前边界

上次 e86870d1 的 journal 只有内存副本；`Storage=volatile`，`/var/log` 又在 `/dev/zram1`。
`/var/log.hdd` 最晚只保存到04:39以前，没有05:25的PM卡点；pstore也为空。
因此取不到原始失联阶段，不能把后来发现的ADC缺陷归因为原来的整机失联。

本轮单阶段脚本保存在 SD 根分区的 `/home/orangepi/e902-recover-20261029T1230Z/`，每次
begin/return/result 均 fsync 文件与目录，并复制到本机。没有改变全局日志策略。
不再使用 `/tmp` 或内存日志作为唯一证据。

| 单独执行的层级 | 实测 | 条件与限制 |
|---|---|---|
| freezer | rc0，1.033s | 1秒test delay；恢复默认配置 |
| devices | rc0，3.812s | `pm_async=0`，串行回调；不进入平台睡眠 |
| platform | rc0，3.927s | 串行回调，包含late/noirq准备；不下线CPU，不调用平台enter |

桌面与相机服务在上述测试期间保留。每次完成后恢复 `pm_test=none`、`mem_sleep=s2idle`、
`pm_async=1`、test delay=5，自己的RTC后备闹钟清理。**只验证了串行回调，不能推广到默认
异步路径、processors/core、真正deep或DRAM调频。** 当前Helios仍未枚举，后续高阶段需恢复
Zero3W自己的调试串口/恢复通道后再推进；标准FTBUS9J4/CH340没有打开。

## 真实发现并修复：GPADC在PM准备后读数全零

对照证据：

1. 初次PM准备后，4路IIO均为0；runtime-active时只读寄存器发现通道选择 `GP_CS_EN=0`，
   control也未使能转换。接口可读、数值在范围内，不等于ADC功能通过。
2. 只unbind/rebind `2521000.gpadc`，通道选择恢复为0xff，采样恢复约
   1796/163/1796/1309。原理图第10页对应启动/DRAM/板型/USB组合选择分压，不能盲接外部电压。
   IIO文件虽名为raw，该厂商驱动返回的是换算后的mV。
3. 让ADC正常runtime autosuspend，再单独跑旧模块的`pm_test=devices`，四路又归零，已复现。
4. 根因：runtime suspend已保存有效寄存器并关时钟/置reset；系统suspend回调仍去读该块，
   把`regs_backup`覆盖成reset状态。系统resume再把禁用的通道配置恢复到硬件。
5. `0043-gpadc-preserve-runtime-suspended-register-state.patch`保存进入系统睡眠前的
   runtime状态；已经runtime-suspended的设备成对跳过系统suspend/resume。runtime-active
   与runtime-PM-disabled设备继续走原路径。没有修改通道、电压或唤醒策略。

新模块板测：

| 场景 | 前后采样 | 结果 |
|---|---|---|
| runtime-suspended → devices | 1796/163/1796/1309 → 完全相同 | PASS，3.842s |
| runtime-suspended → platform | 1796/163/1796/1309 → 1796/163/1797/1310 | PASS，3.806s |
| runtime-active → devices | 1796/163/1796/1309 → 完全相同 | PASS，3.850s |

常开场景的第一次诊断在`power/control=on`后立即读数，转换尚未完成，前采样为0、后采样正常，
该项**未计通过**。加入100ms转换等待并校验非零分压基线后重测，才得到上表PASS；失败记录保留。
读完6秒后恢复runtime-suspended，IRQ仍为0，无连续采样中断风暴。未验证模拟精度/全量程。

## 构建、安装、回退

Orin AGX既有 `zero3w-gpu-fix` arm64 `orangepi:latest` 容器，GCC11.4、最多4 jobs。
复用 `/home/zyi/zero3w-build/kernel/orange-pi-6.6-sun60iw2`，备份在
`output/gpadc-pm1/pre/`；只编GPADC模块：

```bash
make -C kernel/orange-pi-6.6-sun60iw2 ARCH=arm64 CROSS_COMPILE= \
  LOCALVERSION=-sun60iw2 M=bsp/drivers/gpadc -j4 modules
```

Image、.config、内核Module.symvers前后校验相同；未重编内核Image或SCP。
打包脚本 `scripts/rc/make-gpadc-pm-deb.py`要求确切acl4配置/symvers、模块身份与vermagic，
拒绝覆盖已有输出。合法构建和两项拒绝保护实测通过，AArch64 ELF及模块SHA已检查。

Orin产物：`/home/zyi/zero3w-build/output/gpadc-pm1/a733-gpadc-pm-fix_1.0.0+acl4.1_arm64.deb`。
本机接管目录 `e902-recover-20261029T1230Z/` 保留同字节包、源补丁、构建日志及SHA清单。

- deb SHA256：`387091d15cf5bae5a48f176a768da2b98b8cb3bc9f7d5e7fa651c159a0e10763`
- 新模块SHA256：`ba58d39ea627a87735e9df653a1554ce52773716f7161ef9a9ec741642914043`
- 新运行srcversion：`703486286C2EDF2ADA0D077`
- 原模块SHA256仍为：`d7f290c2dd391ddc8ed6decb4248beb3845b1b4b6ce9883993b93a63a966646e`

补充包已正常安装，路径为`updates/a733-gpadc-pm-fix/sunxi_gpadc.ko`，原内核包模块保留。
只卸载/重载了无引用的GPADC，未重启整板。当前initramfs不含GPADC，depmod选中新updates模块；
**新模块的整板重启后加载尚未实测**。补充包与下述新镜像均可交付，原acl4镜像保留。

## 已整合修复的新镜像副本

Orin目录 `/home/zyi/zero3w-acl4-gpadcpm1-delivery-20261029T1310Z/`：

- `images/Orangepizero3w_1.0.2+ce4.acl4.gpadcpm1_ubuntu_noble_desktop_gnome_linux6.6.98.img`
- 大小7990149120B；SHA256 `87356d0b532a5824553f175d0e6aafb588c89a96a12c6336549bf6fbd91996e7`
- 从原acl4镜像（8aea5c57…）复制后，只在其loop挂载的根分区内安装补充包；容器根只读、无网络，
  基底与输入只读。使用已有`ce4_image_updater.py`的MBR解析、挂载身份检查和清理机制。
- 更新前后核对内核、DTB、initramfs、原GPADC模块，且首32MiB启动区哈希相同；基底SHA相同。
- 原严格只读QA **53 OK/0 FAIL**；新增addon只读QA **7/7**，包含dpkg文件校验、模块SHA、
  srcversion、depmod选中新模块、保留旧模块与无安装暂存文件。清理完成，无遗留loop挂载。
- 交付目录保存输入、更新/只读QA脚本、源补丁、README及SHA清单；重新执行应使用新输出目录。
  rootfs日志/时间戳会变化，复现结果应重新计算镜像SHA，不承诺下一次生成相同整镜像字节。

新镜像**未刷卡、未做整镜像启动验收**；当前板测来自现有acl4系统安装同一补充包。

回退（使用中的GPADC先确认没有引用）：

```bash
sudo modprobe -r sunxi_gpadc
sudo dpkg -r a733-gpadc-pm-fix
sudo modprobe sunxi_gpadc
```

## 其他复查与未解决项

- E902正式b51代码44760字节匹配，2秒软件tick200次、共享时钟约24MHz，继续通过；
  这证明timer ISR运行，不保证主循环/所有电源RPC均正常。
- GPU真PowerVR/Zink validate通过；H.264/H.265各30帧约29.7fps；NPU两张golden哈希一致。
- WiFi：6秒上行165.17Mbps、124518400B、重传0；下行187.84Mbps、140902400B、TCP重传65。
  不是长期稳定性/零重传宣称。PM恢复仍可见SDIO DMA OWN等待超时；无证据把它归为根盘故障或
  原失联根因，未做猜测性驱动改动。PCIe无端点时resume有Speed change timeout。
- TRNG读取65536B，约0.434s、256种字节/2048个不重复32B块，仅为非恒定/读取检查，非随机性认证。
- 本次冷启动RTC再次从1970开始，随后网络校时。仓库V1.2原理图第6页将PMIC的BKUPBAT脚标NC、
  VCC-RTC来自RTCLDO；由此推断完全断电后的保时受后备供电限制。当前实板电源/电池条件与
  长时保持未经测量，不能称已修好或通过掉电保持。参考
  [V1.2原理图](../../../hardware/orangepi-zero3w/OPi_Zero3W_V1.2_schematic.pdf)。

当前板子在线；原来整机失联的准确卡点、默认异步PM、processors/core、真实deep、DRAM调频、
DRDY/GINTC硬件转发及外部唤醒仍未完成。ADC修复不替代这些验收。
