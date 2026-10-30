## 只读审查报告（DeepSeek 新会话，不续接旧会话）

### 范围与限制
- 工作目录 `.../mainline612-hw4`，只读。本次会话工具只有 **Read**（没有 Glob/Grep 可用），因此无法枚举 `extra/mpp/` 下 IEP 文件路径，按您的预算条款“预算不足只查 decoder”处理：**IEP 未审**。共 4 次读取：`SUBAGENT-HANDOFF.md`、`extra/rkvdec7/rkvdec.c`、`rkvdec-vdpu381-hevc.c`、`rkvdec-hevc.c`。
- 以下全部是**代码级判断，不构成硬件验证**；未改文件、未执行命令、未接触硬件/串口。

### 摘要
同值 SPS 重协商（EXECUTE_ON_WRITE）在驱动侧本身是自洽的：`rkvdec_add_ctrls()` 在 handler 发布前给 H264/HEVC SPS 置标志（`rkvdec.c:1316-1323`），`rkvdec_s_ctrl()` 在 `vb2_is_busy()` 之后才改 `image_fmt`（`rkvdec.c:219-228`），所以**拒绝路径没有“写了一半”的残留**。但在这条路径周围找到 2 个可证实的未闭环问题。

---

### 缺陷 1：`ctx->colmv_offset` 被 VIDIOC_TRY_FMT 改写，供给 VDPU381 的 colmv 基址 → 越界 DMA
证据链（均在已读文件内）：
- `rkvdec_fill_decoded_pixfmt()` 无条件写 `ctx->colmv_offset = pix_mp->plane_fmt[0].sizeimage`（`rkvdec.c:157`）。
- 该函数被 `rkvdec_try_capture_fmt()` 调用（`rkvdec.c:752`），而 try 路径绑定 `vidioc_try_fmt_vid_cap_mplane`（`rkvdec.c:935`），**没有** `vb2_is_busy()` 检查（对比 `rkvdec_s_capture_fmt()` 的 `rkvdec.c:798-801`）。
- `ctx->decoded_fmt` 不受 try 影响；而 `rkvdec_vdpu381_hevc.c:470`（`reg182_198_colmv_base[i] = buf_dma + colmv_offset`）和 `:490`（`colmv_cur_base = dst_addr + colmv_offset`）直接用这个偏移，**运行期不再用目标 buffer 的实际 plane 长度做校验**。

后果：一次 TRY_FMT 就能把“后续所有正常任务”的 colmv 基址移出已分配 buffer。两个具体触发：
1. TRY_FMT(CAPTURE) 尺寸更大（受 `max()`+frmsize 约束，最大到 65472，见 `rkvdec.c:746-750`，不会报错）；
2. 尺寸相同时换像素格式：`ctx->image_fmt == RKVDEC_IMG_FMT_ANY` 状态下 NV15 也通过 `rkvdec_is_valid_fmt()`，NV15 布局为 `stride=ALIGN(w,4)*5/4`、`stride*(h+h/2)`（`rkvdec.c:142-151`），于是 8bit 流（decoded_fmt NV12、缓冲 2·w·h）拿到 `colmv_offset≈1.875·w·h`，回写 `0.5·w·h` 的 colmv 区 → 超出末尾约 `0.375·w·h` → IOMMU fault 或相邻分配被破坏，而 buffer 仍按 DONE 上报。
   注意 ANY 状态是**长寿命**的：`rkvdec_s_output_fmt()` 会把它重置（`rkvdec.c:860`），只有 SPS 的 s_ctrl 才会设成具体值；若首帧 SPS 的 s_ctrl 在 request setup（capture 已 busy）被 `-EBUSY` 拒掉，ANY 会一直保留。

这不是“容差”问题，是 TRY_FMT 违反“不得改变驱动状态”的 API 约定，且缺一道 `colmv_offset + colmv_size(w,h) ≤ vb2_plane_size(dst)` 的硬校验（`rkvdec-vdpu381-hevc.c:379-513` 内没有）。

### 缺陷 2：`has_sps_st_rps/has_sps_lt_rps` 只置位不清零 → RPS 保护失效，且用上一路流的 RPS 继续解码并报 DONE
- 唯一写入是 `|= !!(ctrl->has_changed)`（`rkvdec.c:205-213`）。在我读过的三份文件里（含 `rkvdec_open()` 的 kzalloc、`rkvdec_s_output_fmt()`、两个后端的 `start/stop`）**没有任何清零**。
- `rkvdec-vdpu381-hevc.c:605-610` 的保护条件是 `!ctx->has_sps_lt_rps && run.sps->num_long_term_ref_pics_sps` 等。标志一旦被某一路流置位，后续在同 fd 上经 S_FMT OUTPUT 换流（或 stop→start）后，新流即使**完全没设 RPS 控制**，条件也为假，于是不告警、直接 `rkvdec_hevc_assemble_hw_rps()`；此时控制值/`st_cache` 仍是上一路流的（request API 保留 p_cur），写入 `reg163_rps_base` 的是旧序列的 RPS → 参考列表/POC 错误，帧仍按 `VB2_BUF_STATE_DONE` 上报。
- 反向路径也不闭环：新 fd 首帧触发告警时只 `dev_warn_ratelimited` 然后照常 `writel(VDPU381_DEC_E_BIT)`（`:619`），`priv_tbl->rps` 在本次会话从未写过（`dma_alloc_coherent` 内容不作零保证）→ 硬件拿垃圾 RPS 解码。

即：这条“保护”既不阻断任务，也不在换流时复位，是“拒绝/异常不传播到用户态 + 状态跨任务污染”的实例。加固方向应是**在该条件成立时把任务判错**（而不是继续执行），并在 `rkvdec_s_output_fmt()`/`stop_streaming()` 里清 `has_sps_*`；不建议放宽任何现有校验。

---

### 附加边界观察（按“最多 2 项”不计入上述缺陷，但请主协调核实）
1. **sizeimage 的 u32 乘积溢出（本次 backport 新增代码）**：`stride * (height + chroma_height)`（`rkvdec.c:150-151`，u32 变量、无溢出检查）。VDPU381 HEVC 的 frmsize 上限是 65472（`rkvdec.c:575-582`），`rkvdec_hevc_validate_sps()` 只比较 SPS 尺寸 ≤ coded_fmt（`rkvdec-vdpu381-hevc.c:530-532`）。举例 47900×47900 NV15：stride=59875，(h+h/2)=71850，乘积 4,302,018,750 → 回绕成约 7.05 MB。实际可利用性受后续 `colmv_size` 至少增加约 1.1 GB 的限制（板上 DMA32 coherent 分配很可能直接失败），所以是**潜在边界缺陷，不是已可复现的越界**。
2. 同类：`y_virstride = hor_virstride * ver_virstride`（`rkvdec-vdpu381-hevc.c:426`、`rkvdec-hevc.c:436`）同为 u32 且无范围检查，写入 `reg020_y_virstride` 前会回绕。
3. `priv_tbl->param_set[pps->pic_parameter_set_id]`（`rkvdec-vdpu381-hevc.c:148`、`rkvdec-hevc.c:159`）以控制值直接索引长度 64 的数组，而 `v4l2_ctrl_hevc_pps.pic_parameter_set_id` 是 `u8`；我无法在本会话读取 6.12 `v4l2-ctrls-core.c` 确认 core 是否已限 ≤63，**未证实，勿计为缺陷**。

### 已检查、在本范围内未见问题的点
- 数组索引：legacy `rps[600]` 以 `j < run->num_slices` 索引，SLICE_PARAMS 控制 `dims={600}`（`rkvdec.c:243`）——范围内；tiles 写入循环 20/22 与 `column_width[10]`(20 值)/`row_height[11]`(22 值)、以及 v4l2 对 `num_tile_columns_minus1≤19`/`num_tile_rows_minus1≤21` 的限值一致（`rkvdec-vdpu381-hevc.c:282-300`）。
- 同值 SPS 重协商本体、s_ctrl 的 `-EBUSY` 分支：无部分写入、无泄漏；`rkvdec_image_fmt_changed()` 对 ANY 返回 false，语义正确。
- 遗留待核实（不计缺陷）：`v4l2_ctrl_request_setup()` 在 6.12 是 void，s_ctrl/-EBUSY 在 request setup 内的返回值如何处理，我未能读 core 源码；若被吞掉，缺陷 1 的触发 2 更容易发生。

RGA 部分本次未读任何 RGA 源码（不在给定读取清单内），维持 `SUBAGENT-HANDOFF.md` 中“放大已禁用、根因未找到”的现状，不作为已通过。
