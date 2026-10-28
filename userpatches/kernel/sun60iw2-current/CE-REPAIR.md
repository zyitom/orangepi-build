# CE（Security System）修复补丁链 0034–0037（2026-10-28T03:33:04Z）

**状态：源码级修复 + 离线验证；编译由 Orin 构建；新内核未上板验收。**
用户已重启并恢复旧系统（旧内核健康由 exec lane 验证）；2026-10-28 的历史
U-Boot hang 事故只作历史记录（lanes/zero3w-zcode-exec/CE-UBOOT-PREFLIGHT-INCIDENT.md），
不代表当前板态。以下事实区分"已修"与"已验"。

## 补丁（按 apply 顺序）
| # | 文件 | SHA256 |
|---|---|---|
| 0034 | ce-v5-gcm-iv-dma-pair-tag-copy-timeout | aa22c6d80bdd7ba9e0b9eec0ab527e74aefcce90868b0ccb906b53726f842f72 |
| 0035 | ce-hash-save-tail-oob-and-err-init | e29b0ca91a39c459f21586a39d6f02961f2dcdaa3f206b1529fa2645514f1c02 |
| 0036 | ce-v5-gcm-typed-spans-sg-safety | 467bed210df8892967daecc1d6ce7c600b95efe5a797de6474545fadd3a246ea |
| 0037 | ce-gcm-shipping-gate-default-off | 908bc369f2bb5de88fe72aedbb5b720d116024ba84f22d0b367a2518c78485dc |

**离线验证（本 lane 临时副本）**：四 patch 依序 `patch -p1 --fuzz=0` 全部
rc=0 零 fuzz 应用到 pristine CE 源（v5/sunxi_ce_proc.c 51a93589…、
sunxi_ce_proc_comm.c 892149a1…、sunxi_ce.c c4807b2f…），结果文件
v5/sunxi_ce_proc.c = 1bcfa02b2fddf98da21030b19a2ec7cea074efdb953766a4a49147d8b3ae5f73、
sunxi_ce_proc_comm.c = cea0ff3999755586131e66c04fdb054d273d3d3daa48a81ef9bd8f54f37d01ea、
sunxi_ce.c = 234ceca9b047d8039b7250ce822ea1d58aa2199c7b73d38c2d5d2af883f5bc41。
另有真实 ARM gcc-13 -fsyntax-only（0037 内容）rc=0。

## 已修（源码级、离线证明）
- SHA512 MSG_MORE 流式失败：save_tail 负偏移 OOB + 未初始化 err 返回
  （0035）。板测旧证据：SS 单发/空 PASS、流式 FAIL；修复后**未上板复验**。
- GCM IV DMA map/unmap 配对错误（4 字节/FROM_DEVICE→真实长度/TO_DEVICE）、
  decrypt tag 用 sg_dma_address 当 CPU 指针 + strncpy 二进制截断、超时
  错误被吞（0034）。
- 方向感知 span / SG 安全（0036，peer 审核）。

## 未验证 / 未修（不称通过）
- **GCM 仍无完整 AEAD 验证与认证失败错误码语义**：ESR 无文档化的
  tag-mismatch 专属码，故 0037 默认**不注册** ss-gcm-aes；generic
  "gcm(aes)" 由通用模板提供，**可能组合硬件 CTR（ss-ctr-aes）**；实际
  驱动链与 API 行为**待板测**，不声称"纯 CPU 路径"。诊断 opt-in
  bootarg（只读参数）：`sunxi_ce.ss_gcm_enable=1`，**不鼓励一般用户开启**。
- key/task_iv/ctr/descriptor 继承的 DMA 句柄问题未全审——**不称全 DMA 修复**。
- 旧镜像 / 板上已装旧默认内核**未改变**；新内核（uImage 0497f318…）**未上板**，
  不做已验声明。

## 证据索引
zero3w-hardware/evidence/111（SS SHA 流式 FAIL）、112（CPU 对照 PASS）、
113（GCM 16B 输出）、109（AES 双向 PASS）；lane
lanes/zero3w-zcode-gpu-probe/（REPAIR-ROUND2-RESULT.md、ce-auth/
CE-AUTH-STATUS-EVIDENCE.md §9、kat/ KAT v4 与注入器离线 rc=0）。
