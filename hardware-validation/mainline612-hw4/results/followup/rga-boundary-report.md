## DeepSeek 只读审查报告（RGA3 参数校验 + 内存导入错误路径）

**范围与限制**：仅读取 `hardware-validation/mainline612-hw4/` 下 `SUBAGENT-HANDOFF.md`、`extra/rga3/rga3_reg_info.c`、`extra/rga3/rga_mm.c`、`extra/rga3/rga_dma_buf.c`、`extra/rga3/rga_hw_config.c`（前 120 行）。未执行命令、未改文件、未上板。下文凡标“真机影响未验证”者均为待测假设，不是已通过结论。

---

### 缺陷 1（参数校验，真缺陷）：1/8 与 8 倍的边界判定用 `>>3`，放行最多 8+7/dst 倍的比例

**代码依据**：`extra/rga3/rga3_reg_info.c:1841-1863`

```c
if (((win0_saw >> 3) > win0_daw) || ((win0_sah >> 3) > win0_dah)) { ... "less than 1/8 times" ... }
if (((win0_daw >> 3) > win0_saw) || ((win0_dah >> 3) > win0_sah)) { ... "more than 8 times" ... }
```

拒绝条件等价于 `saw >= 8*(daw+1)`，即**允许 `saw <= 8*daw + 7`**。例如 `src=103, dst=12`：`103>>3 = 12`，`12 > 12` 为假 → **通过**，实际比例 8.58 倍；而函数自己的日志文本声明限制是“1/8 ~ 8 倍”。`104>>3 = 13 > 12` 才拒绝。也就是说边界不是 8 倍，而是“8 倍再多 7 个源像素”；`daw` 越小越宽（例如 `daw=1` 时 15→1 即 15 倍也通过）。`win1` 分支（1852-1863）同构。

“超过 8 倍”（放大方向，1846-1850）也有同样的 `>>3` 空洞，但当前被 1831-1839 的“放大一律拒绝”先行覆盖，**目前不可达**；等重新启用放大做定位时必须与此处一起修。

**独立修复**：不用移位，用 64 位乘法对齐声明范围，且**不动**已有放大拒绝：

```c
if ((u64)win0_saw > (u64)win0_daw * 8 || (u64)win0_sah > (u64)win0_dah * 8) reject;
```

（用 u64 防止 `daw*8` 在 u32 下溢出；若真机实测 8.5 倍确实逐像素正确，则应把“硬件真实上限”测出来硬编码，而不是保留这种隐式 +7 像素容差。）

**最小测试（纯软件判定，无需看像素）**：用 `tests/rga3-extended.cpp` 发起三组只横向缩小的 RGBA 任务，`src_act_h = dst_act_h = 16`，`vir_w` 补齐到 16：
- `src 96 → dst 12`（8.00 倍）应为通过；
- `src 103 → dst 12`（8.58 倍）**当前被放行，修复后应拒绝**；
- `src 104 → dst 12`（8.67 倍）当前被拒绝。

判据是 dmesg/`rga_job_log` 中是否出现 `win0 unsupported to scaling less than 1/8 times`，不需要上硬件比对像素。若再补一条可选的单变量试验：对 103→12 的结果做逐像素校验，就能判定这个边界洞是“仅校验不一致”还是“已产生真实错误像素”（本报告不预设结论）。

---

### 缺陷 2（内存导入失败清理，真缺陷）：`rga_mm_import_buffer()` 在 `idr_alloc` 失败时只 `kfree`，不撤销已建立的映射

**代码依据**：`extra/rga3/rga_mm.c:2666`、`2673-2687`、`2705-2708`

```c
ret = rga_mm_map_buffer(external_buffer, internal_buffer, NULL, true);   /* 2666：已完成 GUP/DMA 映射 */
...
new_id = idr_alloc_cyclic(...);
if (new_id < 0) { ... mutex_unlock(&mm->lock); goto FREE_INTERNAL_BUFFER; }   /* 2681-2687 */
...
FREE_INTERNAL_BUFFER:
	kfree(internal_buffer);   /* 2705-2708：只释放结构体 */
```

`rga_mm_map_buffer()` 成功后，`internal_buffer` 上已经挂了：`rga_alloc_virt_addr()` 的 **GUP pin 页表数组 + `mmgrab()/mmget()`**（`rga_mm.c:659-665`）、`sg_table`、`dma_map_sg()` 的 IOVA 映射、以及 dma-buf 引用；而失败路径既不调 `rga_mm_unmap_buffer()` 也不 `kfree` 其内部对象，这些引用**永久泄漏**。因为该 buffer 从未进入 `idr`，`rga_mm_session_release_buffer()` / `rga_mm_remove()` 都扫不到它。后果不止内存泄漏：`mm_count/mm_users` 永不回落，被 pin 的进程页也永不释放（真机表现是内核内存与不可回收页单调增长；这一点我在本机未复现，属待测）。

**独立修复**（改动一行，且 `rga_mm_unmap_buffer()` 不取 `mm->lock`，放在 2685 的 `mutex_unlock` 之后调用是安全的）：

```c
FREE_INTERNAL_BUFFER:
	rga_mm_unmap_buffer(internal_buffer);   /* 新增：撤销 GUP/sgt/iommu/mm 引用 */
	kfree(internal_buffer);
```

**最小测试**：需要一个可控的失败注入，做成一次性试验模块（符合交接文档“试验模块 + 普通重启回退”的边界）：
1. 在 throwaway 构建里加模块参数让 `idr_alloc_cyclic()` 强制返回 `-ENOMEM`（或 eBPF kprobe `override_return`，需 `CONFIG_BPF_KPROBE_OVERRIDE`）；
2. 触发一次 `RGA_VIRTUAL_ADDRESS` 导入（GUP 路径），确认用户态拿到错误码；
3. `echo scan > /sys/kernel/debug/kmemleak; cat /sys/kernel/debug/kmemleak` 查看是否出现 `rga_alloc_virt_addr`/`rga_get_free_pages`/`rga_shadow_add_node` 的分配栈；并循环 1e3~1e4 次失败导入，观察 `/proc/meminfo` 的可用/不可回收内存单调下降、进程退出后不回收。修复后同样步骤应无泄漏记录、内存回落。

---

### 已核对、**不**计为缺陷的项（避免重复走这些方向）

- `RGA3_set_reg_win1_info()` 的 CSC 宏用 `WIN0_RD_CTRL_SW_WIN0_CSC_MODE`（`rga3_reg_info.c:672-677`）：数值与 WIN1 宏相同，非功能缺陷（与既有结论一致）。
- `rga3_scale_check()` 里 rotate-90 时 `win1_daw/dah` 只换 dst、`win0` 两端都换：与 `rga_cmd_to_rga3_cmd()`（1601-1618）对 dst 的换位以及 `RGA3_set_reg_win*_info()` 的 `sw/sh` 换位**逐维一致**，不是 bug。
- GUP 路径（`rga_mm.c:211-258`）：部分 pin 失败只对 `0..result-1` 做 `put_page`，调用方 `result` 仍为 0，无二次 put；`mmgrab+mmget` 与 `unmap`/错误路径的 `mmput+mmdrop` 成对；`rga_shadow_setup()` 失败先释放 shadow 节点再归还页，无双重释放。
- `rga_dma_map_sgt()`（`rga_dma_buf.c:86-113`）：`dma_map_sg` 返回 >1 段时先 `dma_unmap_sg(orig_nents)` 再返回错误，不残留半映射；`rga_dma_map_fd()/rga_dma_map_buf()` 的 `attach/map_attachment` 失败路径 `detach`+`put` 数量平衡；`get_dma_buf()` 与 `rga_dma_unmap_buf()` 的 `dma_buf_put()` 平衡。
- 缩放因子计算（`rga3_reg_info.c:124-142`、`511-529`）在“缩小”方向不溢出 16 位字段（参数 = `65536*(dst-1)/(src-1)` ≤ 65536）；`x_by` 两条分支的写法差异（124 行 `x_by==1 && x_up==0` vs 511 行 `x_by==1`）在三种状态互斥前提下等价。

### 明确未核实（不下结论）

- `rga3_check_param()` 的 `vir_w * pixel_stride > data->max_byte_stride * 8`（1885-1891、1899-1905）：`max_byte_stride` 的每 SoC 取值在 `rga_hw_config` 数据表里，我这次未读到该表（`extra/rga3/rga_hw_config.h` 不在该路径下），因此“`*8` 是否使该检查永真/是否本就该乘 8”均**未验证**，不计为缺陷。
- `rga_mm_unmap_channel_job_buffer()` 在 `kfree(job_buffer->addr)` 后**没有把 `job_buffer->addr` 置 NULL**（`rga_mm.c:2167-2171`，对比 fake-buffer 路径 2335 行有置空）：这是二次 unmap 时 use-after-free/双重释放的**结构隐患**，但我读的范围内未找到“同一 `task_buffers` 被 unmap 两次”的调用序列（需结合 `rga_job.c` 的 job 失败清理路径确认），故只作观察项、不计数。
- `rga3_align_check()` 只打日志且返回值在 `rga3_reg_info.c:2066` 被丢弃：属“校验不生效”的代码事实，但无本地证据表明硬件要求该对齐，按你的要求不机械提升为缺陷或建议加保护。
- 放大故障本身（左上少量采样错误、FRM_ONLY 完成中断、readback/1ms 延时仍失败）与上述两处缺陷的因果**未建立**；本报告不把它们写成修复。

**建议的最小推进顺序**：先做缺陷 1 的三组纯软件判定实验（成本最低、可回退、不碰放大路径），同时用注入法验证缺陷 2 的泄漏并修掉；两项都不改动已验收的单核保护与 `reset_error` 拒绝策略。
