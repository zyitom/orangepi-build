# CE（Security System）修复补丁链 0034–0038（2026-10-28T03:33:04Z，0038 追加于同日）

**状态：源码级修复 + 离线验证；编译由 Orin 构建。**
Zero 板已验证带 0038 的 ce4 内核：uImage `4cfca19c…`、GNU build-id
`5266f8be…`、boot_id `0c73f03f…`，正常启动。冻结 KAT（evidence 86）：
V4 **10 PASS / 0 FAIL / 1 SKIP**（SS GCM 默认未注册，预期）；default-gcm-v3
**rc=0，25 PASS / 0 FAIL / 2 SKIP / 0 UNRESOLVED**——两个 SKIP 是冻结脚本
自带的 gcm12 empty-pt / aad-only placeholder，真实边界由 edge 套件覆盖
（empty-pt、aad-only、AAD+PT 的 enc/dec/tamper 与严格 EBADMSG 全 PASS）。
实际驱动链：`gcm(aes)=gcm_base(ctr(aes-generic),ghash-generic)` prio100 bs1、
`ctr(aes)=ctr(aes-generic)` prio100 bs1；直名 `ss-ctr-aes` 仍在（prio260
bs16），SS GCM 仍默认 off（`ss_gcm_enable=N`）。旧 CE3 内核（无 0038）的
default GCM ENOENT 失败已由 ce4 内核解决。**CE4 镜像/软件包交付仍在进行中**，
完整 delivery QA 由 Codex 另审；**SS 硬件 GCM 本身仍未验证**。历史 U-Boot
hang 事故只作历史记录（lanes/zero3w-zcode-exec/CE-UBOOT-PREFLIGHT-INCIDENT.md），
不代表当前板态。以下事实区分"已修"与"已验"。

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

**构建注意**：内核构建必须显式 `LOCALVERSION=-sun60iw2`（UTS 与
`/lib/modules/6.6.98-rt58-sun60iw2` 路径依赖它）。首次构建遗漏该参数，
产生的是隔离的错误构建，**未部署、未用于任何结果**，已废弃；本文件所有
板端证据均来自带 `LOCALVERSION=-sun60iw2` 的构建。

## 已修（源码级、离线证明）
- SHA512 MSG_MORE 流式失败：save_tail 负偏移 OOB + 未初始化 err 返回
  （0035）。旧板证据：SS 单发/空 PASS、流式 FAIL；修复后已在 Zero ce4
  内核复验：V4 的 H1–H6（含流式 H2、129+129）全部 PASS（evidence 86）。
- GCM IV DMA map/unmap 配对错误（4 字节/FROM_DEVICE→真实长度/TO_DEVICE）、
  decrypt tag 用 sg_dma_address 当 CPU 指针 + strncpy 二进制截断、超时
  错误被吞（0034）。
- 方向感知 span / SG 安全（0036，peer 审核）。

## 0038 — SS CTR 退出 generic "ctr(aes)" 名字（Zero 板已验；A7Z 仅构建）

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
- **状态：Zero 板上已验证通过；A7Z 同源补丁仅完成构建，未上板。**
  Zero 证据：`lanes/zero3w-deepseek-exec/evidence/85-ce4-postboot.txt`、
  `86-ce4-kat.txt`（uImage `4cfca19c…`、GNU `5266f8be…`、boot_id
  `0c73f03f…`；V4 10 PASS/0 FAIL/1 SKIP；v3 rc0 25 PASS/0 FAIL/2 SKIP；
  driver `gcm_base(ctr(aes-generic),ghash-generic)`）。这是**默认 generic
  GCM 的软件路径验收**，不是 SS 硬件 GCM 的验证。CE4 镜像/软件包交付仍在
  进行中，镜像未验收、不预填其 SHA/QA 数量。

## 未验证 / 未修（不称通过）
- **SS 硬件 GCM 仍无完整 AEAD 验证与认证失败错误码语义**：ESR 无文档化的
  tag-mismatch 专属码，故 0037 默认**不注册** ss-gcm-aes。0038 把 SS CTR
  从 generic 名隔离后，默认 `ctr(aes)`/`gcm(aes)` 由通用软件模板 over
  `aes-generic`/`ghash-generic` 提供；Zero 板 v3 已实测该**软件路径**
  （含严格 EBADMSG）通过。**这不等于 SS 硬件 GCM 修复**：该实现仍未注册、
  未验收；诊断 opt-in bootarg（只读参数）`sunxi_ce.ss_gcm_enable=1`，
  **不鼓励一般用户开启**。
- key/task_iv/ctr/descriptor 继承的 DMA 句柄问题未全审——**不称全 DMA 修复**。
- 旧镜像 / 旧默认内核备份与健康记录保留；旧 CE3 内核的 default GCM 失败
  已由 ce4 内核解决，但 **CE4 镜像尚未完成/未验收**，不得据此宣称镜像通过。

## 证据索引
zero3w-hardware/evidence/111（SS SHA 流式 FAIL）、112（CPU 对照 PASS）、
113（GCM 16B 输出）、109（AES 双向 PASS）；lane
lanes/zero3w-zcode-gpu-probe/（REPAIR-ROUND2-RESULT.md、ce-auth/
CE-AUTH-STATUS-EVIDENCE.md §9、kat/ KAT v4 与注入器离线 rc=0）。
新内核上板/KAT 与回滚：lanes/zero3w-deepseek-exec/evidence/23-kat-v4-v3.txt、
24-generic-gcm-availability.txt、26/30-gcm-bind-probe*.txt、
CE-GCM-OFF-BOARD-RESULT.md；根因与方案：lanes/zero3w-deepseek-source/
GCM-DEFAULT-REGRESSION-SOURCE-REVIEW.md、GCM-OPTION3-IMPLEMENTED.md；
CE4 内核上板/KAT：lanes/zero3w-deepseek-exec/evidence/85-ce4-postboot.txt、
86-ce4-kat.txt。

## 0039 ce-hash-unmap-pairing（2026-10-28T17:31Z，源码轮；Codex 批准候选
629769933529dc07a98f38a34f1110c4939d6baa6c8d5de353981ff0a24903cf 的 durable 版）
范围严格最小：仅 ss_hash_start() unmap 段——key unmap 加与 map 完全相同的
`#ifdef SS_HMAC_ENABLE` + `CE_METHOD_IS_HMAC(req_ctx->type)` 守卫（消除非 HMAC
的 unmap-without-map）且方向改 TO_DEVICE（配对 TO_DEVICE map）；md unmap 方向
FROM→TO（配对 map）。**不引入** dma handle 保留/新错误 unwind/硬件 desc·DRQ
地址变化；virt_to_phys 恒等假设保持 open（更广 handle 丢弃：skcipher 737/753/
667/674/775/785、GCM 除 0034-iv 外、RNG 883-1090、cdev——均未修，另行提案）。
性质：修复**两个静态可证、默认可达**（hash/hmac 默认注册且优先于软件实现）的
DMA API 合同缺陷；**不是**全 DMA 安全/IOMMU 兼容证明。硬件 KAT 历史（如实）：
exec V4 已真板通过 SS SHA512（direct driver）与 SS ECB/CBC；generic ghash/ctr
GCM 为软件路径；SS 硬件 GCM 保持默认关（0037 门）。预期后继内核版本
1.0.2+ce4.acl2（ACL+P1a），由 exec 后续 Orin 构建；acl1 部署保留为回滚。
验证：独立普通 tempfiles（/tmp/z0039）应用 0034-0038+0039 全 rc0，应用后
v5/sunxi_ce_proc.c 全 SHA=2d2a4962313ebcf1667bd721a8d85d5ee0e5888c136be308459d375e229ddb52；
repo 权威树全程未触碰（PRE SHA 51a93589… 不变）。
