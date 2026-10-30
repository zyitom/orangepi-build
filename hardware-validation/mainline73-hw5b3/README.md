# Linux7.3 hw5b3 当前驱动测试配置

本轮 7.3.0-hw5b #3 的混合和内部回归已经通过，两次实际 RTC 深睡眠唤醒与最终普通重启及数值复测均已通过，当前默认保留该配置。完整回退为 6.12 #14。最新状态与全部范围见 [CURRENT-VALIDATION.md](CURRENT-VALIDATION.md)，原始目录见 ../../output/completion-20261027-205839/CURRENT-RESUME-WORK.txt。

用户最新要求所有工作由当前模型直接执行。此前全部CLI/模型子代理已停用。

固定来源为[官方Linux7.3](https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.3.tar.xz)，SHA25687363c24f10e06321eb362765521094e94471f6bff8bce2d6b3e40f39f004953。[kernel.org](https://www.kernel.org/)本轮再次核对仍列7.3为最新mainline、7.2.13为stable、6.12.114为该LTS分支当前版本；不混淆发布类别。

## 本轮实际修正与依据

1. 组合NPU IOMMU四个寄存器bank依赖三个真实PD，provider用devm_pm_domain_attach_list建立runtime-PM links。此前缺域导致供应设备先恢复时external abort；新配置不再出现该异常。
2. NPU probe最初同步关电等待IOMMU，而probe期间内核还持有supplier引用。真实日志看到provider runtime_usage=2。现通过已有延迟worker释放初始电源引用，保留MMU完全停止后才释放NPU域/时钟的保护。启动成功，空闲NPU/provider均suspended，三核数值通过。没有关闭电源错误或温控检查。
3. 7.3原生HEVC控件必须由核心填写复合type/elem_size。原适配遗留cfg.name使核心将两个控件当作4字节整数，GStreamer明确拒绝注册HEVC。删除两项backport-only name后使用原生80/4字节结构及原生验证；当前模块version7.3-hw5-native-layout2，HEVC逐像素冒烟通过。6.12继续使用其真实兼容验证，不将两者混用。
4. RGA及MPP在原生DMA域上不能调用iommu_set_fault_handler覆盖cookie。provider有独立atomic notifier，保留原生日志、fault report、ACK和真实raw IRQ位。RGA之前已处理；本轮编码实际触发MPP相同WARN后，也给MPP加入永久通知、raw锁保护active任务和同步注销，检查activate返回值。未提交故障任务注入，错误通知路径不能当作已做物理故障测试。未启用的固定IOVA SRAM路径显式EOPNOTSUPP，删除了私有iova_cookie布局访问；正常DDR路径保留。
5. RTC原生AF中断成功ACK后通知RTC核心。6.12 #14及7.3各三次真实整分钟闹钟收到IRQ和0x1a0事件，时间正确；没有伪造事件。备用电池保持/深睡眠唤醒另行标记。
6. 音频从官方7.3板级DTS仅合并ES8388、I2S1@fe480000和音频引脚/供应引用。37项属性变化相对hw5b基础DT精确审查，CPU/NPU/温控/电压/网络及保留内存不变。零数据48kHz双声道播放3.197s，硬件指针推进111968帧、DMA IRQ+24，MCLK12.288MHz。没有打开录音流或声称模拟音质通过。

## 密码测试入口

原模块漏编真实debug统计，已加回与6.12相同的CONFIG_CRYPTO_DEV_ROCKCHIP2_DEBUG定义。随后旧AF_ALG测试按driver名绑定被拒绝；[官方7.3策略说明](https://www.kernel.org/doc/html/next/admin-guide/sysctl/crypto.html)和原生if_alg.h表明默认allowlist并屏蔽ASYNC实现，不能当硬件计算失败。

保持af_alg_restrict=1，使用tests/rkcrypto-hwkat/固定公开向量测试内核crypto API：显式验证所选driver_name，AES ECB/CBC/XTS各key长加解密及MD5/SHA1/224/256/384/512/SM3共23任务。输出与主机独立cryptography/hashlib oracle完全一致，真实请求计数6+6+4+7、IRQ+23、fallback0。模块只有固定KAT及只读计数，不提供通用用户密码服务；压力测试只重复固定KAT。

## 离线重建

对干净官方源码依次应用patches/linux-7.3-hw5b3.patch并复制kernel.config，执行olddefconfig，再运行./build.sh /absolute/linux-7.3。所有构建-j2。八个内核文件零fuzz回放逐字一致；五个当前发布组件在干净副本中分别基于真实Module.symvers链接通过，详见results/。构建路径会影响ELF元数据，以实际部署manifest中的哈希确认二进制身份。

完整音频DTS/DTB位于本目录，audio-dt-proof.json记录相对hw5b的变化；基础hw5b相对#13仅12个超频OPP禁用及NPU IOMMU两项PD属性变化。所有低OPP和原保护保留。

首次hw5、hw5b3 trial3/4/5的原始失败保留。五秒混合FAIL中，密码脚本缺统计接口；内核WARN真正来自MPP运行时cookie冲突，不能误归为Crypto硬件异常。修正后 302.927 秒混合通过：49,680 次 NPU 推理、5,796 次硬件密码任务以及 GPU/RGA/视频；最高49.923°C，cyclictest观测最大7μs。1GB完整memtester、20通道20,000次DMA、8CPU真实KVM、CAN内回环及完整媒体回归通过。五级PM回调和恢复后数值复测通过；实际深睡眠和最终重启在独立结果中记录。
