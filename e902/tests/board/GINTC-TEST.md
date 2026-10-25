# GINTC 闭环验证手册（T38 → T39 更正 → 2026-10-25 重设计）

> **2026-09-29 更正（台账 T39）**：本文旧版用的基址 0x07090000 是 **RTC**，旧结果全部作废。
> 手册 12.1.4 的实例是 `RV_INTERRUPT_CTRL = 0x02056000`（`INTC_CONFIG_REG0..7` 在
> 0x10–0x2C，每位一个 GIC id，1 = 转发；`SYS_INT_STATE0..6` 在 0x100 起）。
>
> **2026-10-25 更新（本轮，离线完成）**：
> 1. **厂商引导链里没有 GINTC 使能序列可抄**——boot0 / bl31(monitor.fex,
>    `plat/allwinner/sun60iw2p1/plat_pm.c`) / u-boot 全量反汇编扫描（字面量池 +
>    movz/movk + lui 三种编码）对 0x02055000 / 0x02056000 **零引用**。bl31 确实会在
>    每次平台初始化和挂起路径配置**邻居块 0x02054000**（0xFFFFFFFF → 0x02054004+0x10*n
>    n=0..12、0x02054104+0x10*n n=0..7、0x020540E0←0xFFFFFBFF），但它从不碰
>    CPUS/RV INTERRUPT_CTRL——**厂商固件从不把 GIC 中断路由给 E902**，T38 追记 9 的
>    "反汇编找写序列"备选路线正式关闭。
> 2. `e902-fw/src/gintc.c` 已按手册几何重写（本轮,构建 sha256
>    8276c861…，槽位尺寸不变 105912 B；反汇编验证只访问 0x02056010..0x0205611C，
>    写操作全部 单位RMW+保存恢复，零 RTC 访问）。
> 3. 新实验设计：转发后中断应到达 **E902 CLIC 输入 54–77**（手册 Table 12-2
>    "GINTC 转发的 GIC 中断"），**不是** CLIC input == GIC id（旧 'U'/'L' 键的
>    假设来自作废的 RTC 区转储，已删除）。

目的：证实 "RV_INTERRUPT_CTRL(0x02056000) 能把大核 GIC 中断路由给 E902"。
固件 `e902/e902-fw/build/fw-scp-padded.bin`（按键见下），全部实验只碰
0x02056000..0x020561FF，寄存器原值保存恢复，不会影响 RTC/bl31。

## 按键（新版固件）

| 键 | 作用 | 写 GINTC？ |
|---|---|---|
| `M` | 只读监听 `SYS_INT_STATE0..6` 3 s，报告哪些 GIC id 正在活跃 | 否（完全只读） |
| `C` | 只武装 CLIC 54–77 计数 3 s：出厂全零配置下是否有任何组线在动 | 否 |
| `G` | 转发 GIC 70（GPADC，板上 `modprobe sunxi_gpadc` = ~4 kHz 风暴）3 s，报告 54–77 各线命中数，然后恢复寄存器 | 单位 RMW+恢复 |
| `H` | 同上，GIC 121（timer@3009000，~70/s，常在） | 同上 |
| `L` | 同上，GIC 69（LRADC） | 同上 |
| `I` | 报告计数 | 否 |
| `g` | 全部解除武装 + 恢复所有动过的配置寄存器 | 恢复 |

## 步骤（板子回来后 ~10 分钟）

```bash
cd /home/zyi/Desktop/orangepi-build

# 0. （推荐先跑，完全只读）确认 GINTC 状态寄存器能看到活源：
#    在 E902 串口控制台按 'M' —— 期望至少看到 gic121 (timer) 活跃。
#    若 SYS_INT_STATE 全 0 也不死心，继续 'G'，因为 state 语义未文档化。

# 1. 刷自研固件（在线，自动备份卡头 + 重算 add_sum + 重启）
bash e902/tools/flash-scp.sh e902/e902-fw/build/fw-scp-padded.bin

# 2. 等 ~40 s 板子回线，开 E902 串口监听（另一个终端）
bash e902/tools/capture-e902-console.sh

# 3. Linux 侧装 GPADC 风暴源
ar0234-port/tools/ssh_board.sh -s "modprobe sunxi_gpadc"

# 4. 顺序按：'C'（基线，期望 none）→ 'G'（GPADC 转发）
#    'H' 可作为无风暴源的对照（timer 常在，不需要 modprobe）

# 5. 判读 'G' 输出：
#    "in5x=NNNN"（某条 54–77 线有大量命中，~4 kHz 量级）
#      → GINTC 闭环证实：记下 GIC id → CLIC input 映射（哪个 in5x 亮）
#    全部 none
#      → 单位转发不够，可能缺组级使能/触发类型；把 'M' 的 state 位亮情况
#        与 CONFIG 位对照后，下一版再试（不要盲目多写位）
```

## 判读与下一步

- **'G' 命中**：闭环成立。把 (gic_id → clic_input) 映射记入台账，再用 'H'/'L'
  验证 2–3 个不同 GIC id，确认映射规律（固定偏移 or 分组）。
- **'M' 能看到 gic121 活跃但 'H' 不命中**：说明 CONFIG 置位之外还有未文档化的
  门（触发类型/时钟/极性）。此时把现象记台账，不要叠写未知寄存器。
- 扫描期间 mailbox 每 0.3 s 窗口内有轮询，bl31 握手不受影响（T29 不变量保持）。
- 风险与回滚：任一环节卡死 → 断电重启；固件槽位改写由 bootpkg.py 自动重算
  add_sum，最坏用 `e902/tools/flash-scp-reader.sh` 读卡器恢复（卡头备份自动生成）。

## 后续（GINTC 闭环之后）

- 在 e902-fw 里实现"接管"演示：E902 独占处理某外设中断、大核休眠时工作
  （与休眠修复联动：PEK/GPADC 由 E902 处理后唤醒大核）。
- 若 'M' 显示的活跃位与 CONFIG 位不能一一对应，考虑向全志索取 12.1.4 的
  寄存器位级文档（现在只有实例地址和一行语义）。
