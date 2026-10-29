# Zero3W 重新上电后的 PM 分层复查及 GPADC 修复

2026-10-29，当前 Codex 直接执行。用户重新上电后 SSH 恢复，boot-ID
`97b2db1e-bd7f-4669-80e5-73d6f44225fe`，仍为 acl4 #9，GNU build-ID
`6287ca929d5ddc6a332d614578ec62d2911c7c31`。未操作 A7Z/OrangePi5、其他串口、原始介质或 SCP。

后续正常重启验收已完成：新boot-ID `be23489e-39d4-4046-9d92-c622cff44b53`，
GPADC补充包自动加载且读数正确；下面原boot的测试保留为历史证据。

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

## 用户已连接的另一根USB：USB3 Device实测通过

2026-10-29 13:24 UTC起，确认用户已将另一个USB口连接本机。初始电脑端没有Zero3W
设备、板端configfs为空，不能据此推断线缆未连接。USB3 Type-C的TCPM实际已处于
device/sink；`6a00000.xhci2-controller`空闲。只创建临时ACM gadget并绑定该UDC，
没有切换USB/供电角色，没有调整USB0的`usb_host`状态，没有暴露磁盘。

- 本机唯一serial：`Zero3W-97b2db1e-usbdiag`，VID:PID `1d6b:0104`；
  by-id为`usb-Linux_USB_Gadget_Zero3W_temporary_USB_diagnostic_ACM_Zero3W-97b2db1e-usbdiag-if00`。
  本次节点`/dev/ttyACM1`，后续须按serial/by-id定位，不能固定tty编号。
- 本机sysfs为`usb2/2-3`、speed=5000；板端UDC为configured/super-speed，`/dev/ttyGS0`。
  这是5Gbps协商速率，不是应用层吞吐测试值。
- 三轮每轮两个方向各4194304字节，包含全部256种字节，两个方向使用不同序列；
  逐字节比较与两端SHA均一致，每个方向总12582912字节。临时登录服务清理后复测同样通过。
- 测试标准serial-getty时发现它继承既有厂商全局autologin设置，已立即停止本轮新启动的
  `serial-getty@ttyGS0`，恢复inactive/disabled，未改既有全局设置。隔离的非自动登录
  transient agetty未取得login提示，随后退出并清理，**登录功能不计通过**。
- 仅留下当前boot的临时ACM数据功能，没有开机自启配置、getty或免密shell。
  重启后该临时gadget消失。桌面/相机/网络仍active、failed units=0、taint仍4096。

USB数据链路已通过，不能继续列为“缺线/没有USB连接”。但USB ACM依赖Linux/USB驱动，
会随设备休眠或系统卡死而失去传输，不能替代独立UART来捕获早期启动、deep或高层PM卡点。
原理图V1.2第11页也区分Type-C DP/USB3口与USB0电源输入口；本次验证的是前者的device模式。
证据：接管目录`usb-link-20261029T1324Z/`，含实际双端校验脚本、原始结果及失败记录。

## USB持续、重连与正常重启续测

后续证据目录为`usb-extended-20261029T1334Z/`；均由当前Codex直接执行。

| 验证 | 实测结果 | 限制 |
|---|---|---|
| ACM同时双向60秒 | PC发送995803788B、接收1064541202B；71989/76958个变长随机帧，逐帧内容、序号、双端SHA完全一致 | 不是物理UART，也不是休眠恢复通道 |
| USB2兼容与USB3重连 | 480Mbps一次、5000Mbps三次，每次枚举后双向各12MiB校验通过 | 软件降速/软断开；没有物理拔插或翻转线缆 |
| USB NCM IPv6链路 | 同根线ping、SSH均通过；与WiFi访问的SSH主机密钥和boot-ID一致 | 临时链路本地地址，无DHCP/默认路由 |
| NCM同时双向20秒 | 约773/844Mbps，PC发送侧TCP重传18次、反向0 | 非零重传，不能称满载实时性通过 |
| 正常重启 | `be23489e`；GPADC模块自动加载为`703486286C2EDF2ADA0D077`，dpkg校验通过；四路1796/163/1796/1309mV | 当前已安装系统的正常重启，不替代新整镜像刷卡启动 |
| 新boot组合负载 | ACM约27秒、双向298005229/391119313B内容和SHA一致；同时NCM约759/788Mbps | 数据正确，但再次出现RT/NOHZ告警 |
| E902只读复核 | USB负载中10秒1000 tick；正常重启后2秒200 tick、正式代码匹配 | 仅timer ISR等既定只读项目，不证明所有RPC/main loop |

重连时最初出现过一次主机端口`Cannot enable`警告，随后恢复到SuperSpeed。后续采用1秒
软断开间隔的4次重连均成功，枚举轮询约0.48–0.97秒；这是限定次数的恢复证据，不能据此
断言线材损坏或已完成连接器长期可靠性测试。

电脑端ModemManager确实将ACM/NCM识别为generic modem，独占`ttyACM1`，随后报告
`Failed to find primary AT port`。新boot最初两次ACM打开返回EBUSY，未计通过；等待探测结束、
端口释放后才获得组合负载PASS。没有关闭全局ModemManager、修改udev/权限或打开其他串口。
`f_acm.c`的默认接口协议为AT V.25ter，解释了它为何会成为探测候选；未声称已永久修复主机探测策略。

首轮持续测试另有测试流程错误：40秒SSH包装截断60秒试验；iperf服务的输出目录尚未创建，
返回209/STDOUT，客户端拒绝连接。随后改用900秒包装、创建输出目录且检查LISTEN，再执行
上述验收。失败/中断原始记录保留，不能将这些首次尝试计为硬件PASS。

### 已复现的满载RT调度瓶颈，尚未修复

新boot也再次出现`RT throttling activated`及NOHZ `handler #80`。本地源码确认后者为
SCHED_SOFTIRQ位；不能仅凭该打印归因USB驱动缺陷，更不能归因为原来整机PM失联。
这两类日志分别为一次性打印和最多10次打印，后续没有新日志不能证明问题消失。

通过只读`/sys/kernel/debug/sched/debug`采样作了对照，所有场景RT配额保持950ms/1000ms：

| 场景 | 同时双向网络速率 | 20秒采样中rt_throttled=1的采样点 | 结论 |
|---|---|---|---|
| 默认USB IRQ落CPU0 | 约763/794Mbps | 326点中CPU0有4点，其他核0；CPU0 rt_time最高951.182ms | 预算耗尽已直接观察到 |
| 仅USB IRQ临时移CPU6 | 约1909/1396Mbps | 325点中CPU6有1点，其他核0；CPU6最高950.014ms | 提高吞吐，仍未消除预算耗尽 |
| 恢复原亲和性、应用每方向限200Mbps | 约199.99/199.97Mbps | 333点全部CPU均0；CPU0最高186.448ms | 限定负载下未观察到节流，不是永久修复 |

中断迁移实验先保存原`0-7`掩码并设置40秒自动回退；现已恢复原掩码、effective CPU0。
没有禁用RT限额、压制日志、改CPU上线状态或加入永久性能策略。正式满载实时性方案仍待处理。
上游也有USB网络与PREEMPT_RT同类告警的
[原始报告](https://lkml.iu.edu/hypermail/linux/kernel/2203.0/05988.html)，仅作为后续研究线索，
不是本板根因或可直接套用的修复证明。

收尾移除临时NCM功能和电脑端内存连接配置，仅保留本boot的临时ACM；没有开机自启、
getty/免密shell或测速进程/回退定时器留存。未测试USB host外设、DP、真实deep/高层PM等缺少
相应附件或独立UART取证条件的项目。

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
**新模块的整板正常重启后自动加载已在be23489e实测通过**，读数正确；新整镜像仍未刷卡。
补充包与下述新镜像均可交付，原acl4镜像保留。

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
