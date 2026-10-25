# N8：固定模式的 AWB 钉扎 —— 软件完成（2026-10-25，camera-e902 lane，离线）

> 状态：**软件已实现并离线验证；bake 路径需上板验收**。证据等级按仓库惯例标注。
> 背景：第十一轮固定模式重设计为直通架构后挂账 N8（"AWB 钉扎需要重生成参数文件，
> 未实现"）。本轮把 `awb=fixed`+`wb_temperature` 从"解析了但没人消费"补成完整链路。

## 实现

**1. `tools/make_isp_bin.py --pin-awb CT`**（重生成路线，host 工具）
- 写 C14 板上已验证的字节组合（结构体偏移，文件 +74）：`manual_en(88)=1`、
  `ae_en(90)=0`、`awb_en(92)=0`、`isp_color_temp(76)=CT`；与 `ar0234::apply_fixed_mode()`
  完全同一套偏移。
- WB 增益本体来自 awb 光源表（C14 实测：libisp 按 CT 从表推导，逐帧恒定），
  所以与 `--awb-table kurokesu`（默认）组合即得一致增益。
- 范围校验 1500–15000 K，越界 exit 1。

**2. `apps/ar0234-3ad.cpp` 固定模式 bake（N8 主路径，复审后改 Opt-in）**
- 触发条件（C5 修正）：`mode=fixed` + `awb=fixed` + `wb_temperature=K` +
  **`wb_bake=1`（显式选择加入，默认关）**。只有 `wb_temperature` 时打告警
  说明运行时行为不变（WB=上一会话遗留），并指路两条路：已验证的
  `make_isp_bin.py --pin-awb` 重生成参数文件，或 `wb_bake=1` 选择实验性
  warmup bake。已上板验证过的 fixed 启动路径不因配置了色温而改变。
- bake 过程：`PinnedParamGuard`（新 TU，不链 libisp）**构造时**即把原字节+
  权限写到同目录 `.pinbak.<pid>` 安全副本 → `apply_fixed_mode` 钉文件 →
  2 s `Isp3A` 会话 → 恢复 = 副本原子 rename 回原文件 + **回读逐字节比对**，
  比对通过才算恢复成功。中途任何异常由析构函数兜底恢复；恢复本身失败时
  副本保留在盘上并在 stderr 报路径，原字节绝不静默丢失（C4 修正）。
- 任何一步失败：打日志、回退到纯直通（WB=上一会话遗留），不退出、不阻塞。
- `mode=auto` + `awb=fixed`：明确拒绝并提示原因（已验证的字节组合会连 AE 一起
  冻住；auto 下单钉 WB 的字节组合未验证，不臆造），指路 `--pin-awb`。

**3. `userspace/tests/conf_host_test.cpp` + `tests/pinned_guard_host_test.cpp`
   + `make hosttest`**
- conf 解析单测（host 可跑，不需要板）：bake 选择加入快乐路径 / 仅温度无
  wb_bake（告警+不开）/ `wb_bake=0` 显式关闭静默 / `wb_bake=1` 缺温度告警 /
  `wb_bake=maybe` 拒绝 / auto+pin / 缺温度告警 / `wb_temperature=0` 拒绝 /
  文件缺失默认 auto。
- guard 单测（注入失败，无需硬件）：改后恢复（字节+权限+无 .pinbak 残留）/
  异常穿透后析构恢复 / **目录写权限剥夺 → rename 失败 → 恢复如实报失败且
  安全副本含原字节** / 空文件构造即拒。开发中该测试抓出两个真 bug：
  成员初始化 `+=` 把 file_ 改成了副本路径（恢复成 no-op），以及"恢复时才写
  副本"会让注入点之前的失败丢备份——都已在实现里修正（副本改为构造时写）。

## 验证（全部可复现，命令+结果）

| # | 命令 | 结果 | 等级 |
|---|---|---|---|
| 1 | 基线复现：`python3 tools/make_isp_bin.py isp/template_gc05a2_a733.blob tuning-ref/kurokesu_libcamera_vc4_ar0234.json /tmp/industrial-repro.bin --gamma-table linear --set defog=0 --set lca=0 --set gca=0 --set sharp=0 --set pltm=0 --set drc=0 --set cem=0 --set cnr=0 --set gtm=0 --note "industrial: ..."`（fix-round REPORT.md 174 行的原命令） | 与 `isp/isp_param_industrial.bin`（md5 f3fe7e50…）**主体逐字节一致**，仅 20 B 时间戳字段内 8 字节不同（0x9..0x13，即生成时刻） | 确认 |
| 2 | 同命令 + `--pin-awb 5000` → 字节回读 | `manual_en=1 ae_en=0 awb_en=0 isp_color_temp=5000`；与基线的主体 diff **恰好** = {150..153(color_temp u32),162,164,166}，无其他字节变化 | 确认 |
| 3 | `--pin-awb 99999` | 拒绝，exit 1 | 确认 |
| 4 | `make -C userspace hosttest`（两次，含增量） | `conf host test: all passed` + `pinned guard host test: all passed`，exit 0 | 确认 |
| 5 | host 上 `g++ -c` 全部 11 个 userspace 源（board-include 提供头） | 10/11 通过；仅 `ar0234-cv-consumer.cpp` 因 host 无 OpenCV 头失败（既有板载依赖，与本轮无关） | 确认 |
| 6 | **arm64 目标构建（C6）**：`sh userspace/crossbuild-arm64.sh` —— aarch64-linux-gnu-g++-13 编译 v4l2/isp3a/ar0234conf/pinned_param_guard/ar0234-3ad 五个 TU 并链接**真厂商库**（sun60iw2 rootfs 物料 deb `libAWIspApi_602_1.0.0_arm64.deb` 解出的 libAWIspApi/libisp/libisp_ini，ELF aarch64 确认） | 真实 ARM aarch64 PIE 可执行文件（NEEDED 含 libAWIspApi.so，PinnedParamGuard 符号在目 标文件中，BuildID 见脚本输出；复跑 sha256 426906f4…） | 确认（编译+链接证据；运行仍需板） |

## 边界（如实）

- **bake 的 2 s 会话→ctx 保存→恢复参数文件 这一环未上板**。"会话结束后内核恢复
  last-session ctx"是既有观察（直通模式注释所据），但"短 bake + 文件恢复"组合的
  实际效果（WB 增益是否如预期钉住、AE 是否在 bake 窗口内抖动后被子设备写覆盖）
  需要板子。**板上验收配方**：`wb_bake=1` + `wb_temperature=6500` 出流抓 raw 帧，
  与 `make_isp_bin.py --pin-awb 6500` 参考参数文件的帧比 R/B 通道均值（应差几个
  百分点内）；再 3000 K 重复一次确认均值随色温同向移动。验收通过前 bake 保持
  实验/默认关，不宣称 N8 硬件闭环。失败形态已被回退路径覆盖（继续纯直通，
  行为=第十一轮）。
- `--pin-awb` 生成的参数文件本身走 C14 已验证的 libisp 路径（auto 会话即生效），
  但"新参数文件 + 三处装机位置 + 删 ctx"的装机流程没变（fix-round P0-3）。
- 板子当前不可达（ssh No route to host，2026-10-25），本轮全部离线。
