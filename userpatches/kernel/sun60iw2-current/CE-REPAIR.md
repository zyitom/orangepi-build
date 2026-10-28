# CE（Security System）修复补丁链 0034–0038（2026-10-28T03:33:04Z，0038 追加于同日）

**状态：源码级修复 + 离线验证；编译由 Orin 构建。**
Zero 板已实际启动过 ce-gcm-off 新内核（uImage 0497f318…、GNU build-id
378988c8…）：V4 的 SHA512 六 case + ECB/CBC 共 **10 PASS**、SS GCM 预期
**SKIP**；但 default-gcm-v3 bind generic `gcm(aes)` 返回 **ENOENT（rc=1）**，
已按规则原子回滚到旧内核（fde2aef1… / GNU 250d9cb3…，旧内核健康）。
本轮新增 **0038**（SS CTR 退出 generic 名字）为**源码级候选，尚未构建、
未上板、未跑新 KAT**。历史 U-Boot hang 事故只作历史记录
（lanes/zero3w-zcode-exec/CE-UBOOT-PREFLIGHT-INCIDENT.md），不代表当前板态。
以下事实区分"已修"与"已验"。

## 补丁（按 apply 顺序）
| # | 文件 | SHA256 |
|---|---|---|
| 0034 | ce-v5-gcm-iv-dma-pair-tag-copy-timeout | aa22c6d80bdd7ba9e0b9eec0ab527e74aefcce90868b0ccb906b53726f842f72 |
| 0035 | ce-hash-save-tail-oob-and-err-init | e29b0ca91a39c459f21586a39d6f02961f2dcdaa3f206b1529fa2645514f1c02 |
| 0036 | ce-v5-gcm-typed-spans-sg-safety | 467bed210df8892967daecc1d6ce7c600b95efe5a797de6474545fadd3a246ea |
| 0037 | ce-gcm-shipping-gate-default-off | 908bc369f2bb5de88fe72aedbb5b720d116024ba84f22d0b367a2518c78485dc |
| 0038 | ce-ctr-keep-off-generic-name | 11db71b834f351707e824975807a26324f9f4ba23ed217fc7d1b1cba5320bbbc |

**离线验证（本 lane 临时副本）**：五 patch（0034–0038）依序
`patch -p1 --fuzz=0` 全部 rc=0 零 fuzz 应用到 pristine CE 源
（v5/sunxi_ce_proc.c 51a93589…、sunxi_ce_proc_comm.c 892149a1…、
sunxi_ce.c c4807b2f…），结果文件：
v5/sunxi_ce_proc.c = 1bcfa02b2fddf98da21030b19a2ec7cea074efdb953766a4a49147d8b3ae5f73
（0034+0036 后，0038 不改动它）、
sunxi_ce_proc_comm.c = cea0ff3999755586131e66c04fdb054d273d3d3daa48a81ef9bd8f54f37d01ea
（0035 后）、
sunxi_ce.c = **3d568fb86199115447c0e7e4db738086d85e98a1e510806078f457f4eb7c6163**
（0037+0038 后；0037 单独时为 234ceca9…）。
另有真实 ARM gcc-13 -fsyntax-only（0037 内容）rc=0。

## 已修（源码级、离线证明）
- SHA512 MSG_MORE 流式失败：save_tail 负偏移 OOB + 未初始化 err 返回
  （0035）。板测旧证据：SS 单发/空 PASS、流式 FAIL；修复后**未上板复验**。
- GCM IV DMA map/unmap 配对错误（4 字节/FROM_DEVICE→真实长度/TO_DEVICE）、
  decrypt tag 用 sg_dma_address 当 CPU 指针 + strncpy 二进制截断、超时
  错误被吞（0034）。
- 方向感知 span / SG 安全（0036，peer 审核）。

## 0038 — SS CTR 退出 generic "ctr(aes)" 名字（源码级，待新构建/新 KAT）

- **实测背景**：gate（0037）默认关后，`/proc/crypto` 无 `gcm(aes)` 实例；
  AF_ALG bind generic `gcm(aes)` 返回 ENOENT（rc=1）。按源码契约推断
  （最终以新 KAT 实测为准）：`gcm` 模板要求它 grab 的 ctr skcipher
  `cra_blocksize == 1`（crypto/gcm.c `crypto_gcm_create_common`），而本驱动
  以 generic 名 `ctr(aes)` 注册 CTR 且声明 blocksize=AES_BLOCK_SIZE(16)；
  模板实例化失败后 crypto manager 不向上传递错误，用户态只看到 ENOENT。
  `ccm(aes)` 因同一 ctr 契约同样失败。
- **改动（只动注册名字）**：注册前把该条 `cra_name` 由 `ctr(aes)` 改为
  `ss-ctr-aes`；`cra_driver_name` 与 `cra_blocksize` 原值不变。generic
  `ctr(aes)` 由通用 `ctr` 模板 over `aes-generic`（blocksize 1）提供；
  直名 `ss-ctr-aes` 仍可分配用于诊断。驱动内无依赖 `cra_name` 的控制流
  （模式选择走 `req_ctx->mode`），重命名对重复调用幂等。
- **状态：源码级候选；未构建、未上板、未跑新 KAT。** 不得写"已修复验证
  通过"；验收标准 = 新 build 后冻结 V4 仍 10 PASS/1 SKIP，且
  default-gcm-v3 出现 `gcm(aes)` 并含严格 EBADMSG 全过。

## 未验证 / 未修（不称通过）
- **GCM 仍无完整 AEAD 验证与认证失败错误码语义**：ESR 无文档化的
  tag-mismatch 专属码，故 0037 默认**不注册** ss-gcm-aes。gate 关闭后实测
  generic `gcm(aes)` bind 为 ENOENT（模板因 ctr blocksize 契约失败）；
  0038 把 SS CTR 从 generic 名隔离后，默认 `ctr(aes)` 应由通用软件模板
  over `aes-generic` 提供，实际驱动链与 API 行为**以新 KAT 为准**（0038
  尚未构建/未板验）。诊断 opt-in bootarg（只读参数）：
  `sunxi_ce.ss_gcm_enable=1`，**不鼓励一般用户开启**。
- key/task_iv/ctr/descriptor 继承的 DMA 句柄问题未全审——**不称全 DMA 修复**。
- 旧镜像 / 旧默认内核健康（已回滚复验）；新内核 0497f318… 已上板，但其
  default GCM 失败、CE 修复**未通过本阶段验收**；0038 待新构建/新 KAT。

## 证据索引
zero3w-hardware/evidence/111（SS SHA 流式 FAIL）、112（CPU 对照 PASS）、
113（GCM 16B 输出）、109（AES 双向 PASS）；lane
lanes/zero3w-zcode-gpu-probe/（REPAIR-ROUND2-RESULT.md、ce-auth/
CE-AUTH-STATUS-EVIDENCE.md §9、kat/ KAT v4 与注入器离线 rc=0）。
新内核上板/KAT 与回滚：lanes/zero3w-deepseek-exec/evidence/23-kat-v4-v3.txt、
24-generic-gcm-availability.txt、26/30-gcm-bind-probe*.txt、
CE-GCM-OFF-BOARD-RESULT.md；根因与方案：lanes/zero3w-deepseek-source/
GCM-DEFAULT-REGRESSION-SOURCE-REVIEW.md、GCM-OPTION3-IMPLEMENTED.md。
