# A733 本次续作结果（2026-10-30 本地）

本轮已推进至现有硬件与恢复条件下可安全验收的停点。用户更正后停止 GPT 子代理，
后续辅助均通过 `/home/zyi/zcode.sh` 配置的 GLM 执行；没有改账号池、代理或全局模型配置。
未刷 SD/引导区、未换 SCP/boot0、未改运行 DTB，未操作 Orange Pi 5。

## 当前交付与实测

| 范围 | 结果与实际边界 |
|---|---|
| Zero3W CE | acl6 #11 已通过普通 deb 更新运行。修复 v5 RNG 长度越界/返回契约、HMAC 清块与长密钥归一化。HMAC 探针 16/16，hash KAT 239 PASS / 0 FAIL / 1 历史 SKIP，带内核身份闸门的 RNG 边界负测通过。 |
| Zero3W 功能回归 | PowerVR/Zink validate、AR0234 H264/H265 各 30 帧 VE 编码、NPU 双图 golden 校验通过；服务恢复，临时诊断模块卸载，被测窗口无新增 WARN/BUG/Oops。 |
| 40-pin | UART2 11↔13 三档二进制回环、PB0/PB1 双向 GPIO 通过；SPI3 受测档位 187.5kHz–16MHz 回显通过。PE1/PE3（23↔21）未观测连通，PE2/PE3（19↔21）有双向响应。只能说数据与后者相符，不能由软件断定跳线实物位置。 |
| 蓝牙 LE | 内核/BlueZ 扩展扫描成功发现多个设备。撤回“固件缺 scanner、必须换固件”；传统 hcitool 命令返回 0x0C 的具体状态原因未定，真实 LE 连接仍未测。 |
| DWC3 RT | 有效窗口中，IRQ/线程置 CPU6（A76）时双向各约 2.19Gbps，置 CPU0（A55）时各约 0.75Gbps。跨核心、频率、事件批量混杂，不能据此证明固定 1ms 驱动 bug 或排除轮询热点。保留亲和性缓解，未交付猜想性内核修改。 |
| RT 缓解源码 | Zero3W overlay 脚本/unit 与镜像 hook 已收录；安装/enable 失败传播。IRQ 身份守卫 11 项用例通过；板上文件与源码相同，主动从 CPU0 恢复 IRQ/两线程到 CPU6、12 秒保持通过，避免逐进程 cat 派生命令。服务 active/enabled。 |
| A7Z hw.r4 | Orin 独立源码 + 完整 38 补丁，4 jobs 原生构建约 24 分钟完成。4 个 arm64 deb、同次独立 GPU 模块已复制本机并核验；包内 Image 与构建一致，DTB 与已板验 HW-r3 字节一致，运行板/镜像/新包 config 一致。**新包未安装、未板验。** |
| 构建链 | 两仓修复 eval/tee 掩盖 make/打包失败；缺状态 fail-closed。8 类错误传播与 7 类并发参数回归通过；修正 GPU vendor 绝对链接与 VIN 0006 基线上下文。旧污染缓存未作为新包输入。 |

Zero 运行 build-id：`99ae36d95b3fc8ba488f52faf9e3fbd31e643d0c`。
A7Z hw.r4 完整 ELF build-id：`7adba67e8e2a4227d6da0006ae21ce3becab02c8`。
A7Z 本机交付目录：
`/home/zyi/.local/state/zcode-build-host/a7z-hw-r4-kernel-20261029T2048Z/`
（README.md、SHA256SUMS、checks/LOCAL-VERIFICATION.json；GPU 不在内核 deb 内，须按配套组装关系使用）。

## 剩余停点

- **A7Z 新内核启动验收**：普通 deb→uImage 更新链路已核实；但没有建立已验证的
  独立复位/早期挂死自动回退链。watchdog 驱动/节点存在，当前武装状态与早期启动
  接续未验证，不能当作恢复保障。用户当前不能人工恢复，因此保留已核验文件。
  不宣称硬件复位手段绝对不存在，也不把串口重传/刷卡说成唯一备份办法。
- **MMC / DRDY**：删除 OWN 死等待后，异常路径 DMA 停止与 unmap 的安全边界仍开放；
  DRDY 的共享 IRQ、RV32→ARM64 读取协议仍需实板验证，候选未应用。正式 SCP 当前未部署 DRDY。
- **异常与电源路径**：既有 hwrng timeout/DMA 清理、错误注入、DRAM/DVFS/SCP 试验等
  没有安全故障验收条件，本轮未强行开展。DWC3 未定位单函数热点，不宣称驱动根治。
- **物理资源**：21↔23 的实物接线、新整合镜像刷卡/冷启动、未接的显示/CSI/USB/PD/
  UFS/PCIe 外设与真实 BLE 对端等仍待对应条件；没有把构建成功扩大为整机验收。

## 后续直接读取的记录

- [Zero 当前状态](../ORIN-BUILD.md)、[acl6 实板结果](../scripts/rc/README-ce-acl6-board-results.md)
- [接线与 I/O](../e902/verify-logs/lane2-20261029T1757Z/REPORT.md)、[MMC/DRDY 审查](REPORT.md)
- [蓝牙更正](BT-LE-RESULTS.md)、[DWC3 测量与缓解源码](../e902/doc/e902/CONTINUE-20261030-PM-DWC3-RT-CLOSE.md)
- [A7Z 构建交接](/home/zyi/Desktop/a7z-build/a7z-port/docs/clean-rebuild-hwr4-20261030.md)、[A7Z 恢复边界](/home/zyi/Desktop/a7z-build/a7z-port/docs/RECOVERY-BOUNDARY-20261030.md)

所有本轮临时构建/测试进程已结束，串口归还；保留正式服务与回退文件。
Zero 仓原有未跟踪 DRDY 实验、历史日志与 progress/state 文件原样保留，A7Z 工作区干净。
