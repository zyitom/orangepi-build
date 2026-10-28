# 构建规则（本仓库：Orange Pi Zero 3W / A733）

## 默认重型构建机：Jetson Orin AGX（不在本机 x86 开 Docker/QEMU）

- SSH `zyi@192.168.55.1`（arm64）。默认重型构建主机固定 Jetson Orin AGX；
  **当前已验证的执行环境是 Orin 上的 arm64 容器**（`orangepi:latest`），内核/rootfs/
  镜像组装等重型构建在其中执行。不要自动退回本机 x86 Docker/QEMU；固定的是
  主机而非永久强制容器（本轮不做裸机迁移）。本机只做权威 Git、源码编辑与协调。
  模型执行唯一入口 `source /home/zyi/zcode.sh`（模型由该脚本配置）；
  账号池/代理/全局模型配置不动。旧入口（deepseek.sh / glm.sh 等）及其旧会话
  全部退役、不可恢复，不做 fallback。
- 实测：Zero3W / A7Z 的 Noble+GNOME 镜像在 Orin 原生缓存组装约 6 分钟
  （x86 Docker/QEMU 同流程数小时且曾反复中断）。
- Orin 不可达时：保留现场并报告，等待人工决定，不自动换回本机 x86。
- 每台主机同时最多一个大构建；编译最多 4 jobs。

## Orin 上的树与产物（详见仓库根 ORIN-BUILD.md）

- Zero3W 隔离源树：`/home/zyi/zero3w-build`（本仓库 `zero3w` 分支的构建快照）。
- 先核对实际进程、容器、缓存、debs 与产物，再决定重跑范围；已验证且相关输入未变的内核/U-Boot 包直接复用；
  只有已证实缺陷或相关输入变化才重新编译。
- 本机 Git（本目录）与 Orin 同步树分开核对，不假定字节一致。

## 通用约束

- 保留既有修改：不 reset/clean、不全树 `git add`，只选择性提交本轮文件。
- 模型执行唯一经 `source /home/zyi/zcode.sh`（模型由该脚本配置），不启动其他模型，
  不使用/不恢复旧入口（glm.sh / deepseek.sh / zcode-claude.sh）及其旧会话作为
  本项目入口或 fallback（旧会话已退役、不可恢复）。
- 无唯一明确目标介质与覆盖授权，不刷写真实磁盘/引导区；构建成功不等于
  软件验收完成，更不等于上板通过。
- 本任务不操作 Orange Pi 5 / RK3588。
