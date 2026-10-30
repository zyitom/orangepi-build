# DeepSeek 只读复核：vdec-layout-fix.patch

## 复核范围（已用完 4 次读取）

- 补丁全文：`output/completion-20261027-205839/rga-followup-20261028-2009/vdec-layout-fix.patch`
- `hardware-validation/mainline612-hw4/extra/rkvdec7/rkvdec.c` 第 1–330 行（colmv_size、fill、reset、try/s_ctrl）、760–960 行（try/s capture、s output、G/ENUM fmt）、1390–1530 行（rkvdec_open 及错误标签）
- 未读 330–760、960–1390 行，因此 **`rkvdec_reset_coded_fmt()` 与 coded/decoded 格式表本身未被我核对**，下文对此有依赖的结论均已标注。

## 结论：在已核对范围内未发现补丁引入的确定缺陷

逐项回答你列出的四类问题：

**1）失败时状态半写 —— 未发现**
- `rkvdec_reset_decoded_fmt()`（190–207）现在把 `decoded_fmt` 和 `colmv_offset` 放在最后一次提交，fill 失败时两者都保持原值，不再出现“`f` 改了但 ctx 没改”或相反。
- `rkvdec_s_ctrl()`（244–257）在调用 reset 前保存 `old_image_fmt`，失败回滚；`vb2_is_busy()` 早退时没有写任何 ctx 字段。`has_sps_st_rps/lt_rps` 的置位不属于格式状态，且是既有 warning 语义，不构成本补丁的回归。
- `rkvdec_s_output_fmt()`（884–906）把默认 capture 布局的准备（fill）放在 `coded_fmt_desc/coded_fmt/decoded_fmt/colmv_offset` 赋值之前，失败即返回且 ctx 零改动；之后 colorspace 传播和 `image_fmt = ANY` 仍按原顺序。
- `rkvdec_s_capture_fmt()`（822–842）先 `try` 成功再一次性写 `decoded_fmt` 与 `colmv_offset`。`sizeimage - colmv_size` 不会下溢：`try` 里的 fill 总是把 `sizeimage` 重算为 `size + colmv_size` 且 `size >= width*height > 0`，用户传入的 sizeimage 已被覆盖。
- 唯一“部分写入”是 `rkvdec_try_capture_fmt()` 失败前已改了调用者 `f` 的 pixelformat/width/height —— 这是 V4L2 TRY_FMT 的正常语义，不是缺陷。fill 自身在通过全部检查前只读不写（memset/plane_fmt 在末尾），这点比旧版好。

**2）SPS 同值执行 / ANY 格式回归 —— 未发现（且非本补丁引入）**
- `rkvdec_image_fmt_changed()`（74–81）对 `ANY` 返回 false，`s_ctrl` 因此不 reset；同值同理不 reset。这两个函数本补丁未修改，行为与补丁前一致。
- 新代价仅是：一旦真的需要 reset 而 fill 失败，控制写会失败并回滚 `image_fmt`，这比旧版“写一半”更严格，不构成回归。
- `s_output_fmt` 用 `desc->decoded_fmts[0].fourcc` 取代 `enum(0, ANY)`：由于 `rkvdec_image_fmt_match()` 在任一侧为 ANY 时恒真，`enum(ANY, 0)` 恰返回 `decoded_fmts[0].fourcc`，语义等价。

**3）S_CAPTURE / OUTPUT / open 默认路径 —— 三处都已覆盖；但 open 路径有一个必须先确认的前提（见下节）**
- `rkvdec_fill_decoded_pixfmt()` 的三个调用点分别传 `&colmv`、`NULL`、`&colmv`，没有遗漏的调用点或残留的 `ctx->colmv_offset` 直接赋值（在 1–330、760–960 内检查；330–760 段若有旧调用点会因签名不匹配而编译失败，风险很低但未逐行确认）。
- open 的错误路径本身正确：`err_free_ctx` 只做 `kfree(ctx)`（1439–1441），`goto` 发生在 `v4l2_fh_init()`/`v4l2_m2m_ctx_init()` 之前，不会误调 `v4l2_fh_exit` 或 release m2m。

**4）u64 校验 —— 有效，但边界上有一处保护不到的地方**
- `stride`、`size`、`colmv_size` 均为 u64，`size + colmv_size > U32_MAX` 是真正的 64 位判断，赋给 u32 `sizeimage/bytesperline` 前已拦下，不会回绕。`size` 无需单独判（≤ size+colmv）。`stride > U32_MAX` 不可达，属冗余但无害。
- **u64 校验挡不住 `variant->ops->colmv_size()` 的参数被截成 u16**（`rkvdec_colmv_size`/`vdpu383_colmv_size` 原型为 `u16 width, u16 height`，121–129 行）。只有当 `desc->frmsize.max_width/max_height > 65535`（或 frmsize 未完整填充导致 `v4l2_apply_frmsize_constraints` 整体不生效）时才可能出错；frmsize 表我未读到，故按“当前被 frmsize 约束在 u16 内”视为可接受，不作为缺陷上报。同理 `colmv_size` 内部 `128*DIV_ROUND_UP*DIV_ROUND_UP` 在 u16 上限（4096×4096）时为 2^31，不溢出 u32。
- 尺寸公式：NV12 = `w*h + 2*ceil(w/2)*ceil(h/2)`，NV16 = `w*h + 2*ceil(w/2)*h`，偶数宽时 `2*ceil(w/2)=w=bytesperline`，与 6.12 ceil-chroma 规则一致；奇数高时也确实修掉了旧 `*3/2` 向下取整少算的问题（如 1920×1081 现在多算 960 字节）。NV15/NV20 沿用了旧布局（NV15 半高色度、NV20 全高），与补丁前逐字节相同。奇数宽时 `bytesperline=width` 与 size 里按 `w+1` 计算的色度行宽存在 1 字节/行的“富余”，只多不少，且 rkvdec 尺寸通常按步长对齐，不构成越界。

## 唯一需要动手确认的点（未证实，但一旦成立即为 open 必然失败）

新增的 `if (!width || !height) return -EINVAL;`（142–143）让 `rkvdec_reset_decoded_fmt()` 变成可失败，而 `rkvdec_open()` 现在会在 0×0 时直接 `goto err_free_ctx`（1415–1417）。

关键前提：`rkvdec_reset_fmt()` 会 `memset(f, 0, sizeof(*f))`（181 行），所以 `rkvdec_reset_coded_fmt()` 若没有显式给 `coded_fmt.width/height` 赋值，open 时就是 0×0。若该 backport 沿用 mainline 写法（reset 后不填尺寸），则：
- 每次 `open()` 都返回 `-EINVAL`（旧代码只是让 `v4l2_fill_pixfmt_mp(0,0)` 产出 0 布局，返回值被忽略，因此能打开）；
- 在 S_FMT(OUTPUT) 之前先设 HEVC/H264 SPS（允许的顺序）时，`s_ctrl` 也会因 reset 失败而报 `-EINVAL`。

我受读取次数限制没有看到 `rkvdec_reset_coded_fmt()`（位于未读区段），所以这条**不判定为已确认缺陷**。验证方法只需看该函数是否显式设置 `width/height`（或 `ops->reset_fmt` 里是否设置）。若确实为 0，建议改法二选一：把零尺寸判断从“fill 报错”改为在 0×0 时产出 0 布局（保留 switch 的格式校验），或让 open 路径在 0×0 时跳过 reset 失败。这样不影响补丁原本要修的两件事（TRY_FMT 副作用、u32 溢出）。

## 其他观察（均非 bug，不建议在本补丁内处理）

- fill 新代码用空格缩进（135–136 等行），与文件 tab 风格不一致，仅 checkpatch 层面。
- 330–760/960–1390 段未逐行审计，仅能说补丁未新增其调用点。
- 你指出旧 RPS flag 继承与缺失只 warning、以及 `dma_alloc_coherent` 已清零、不应把控制值内容说成垃圾——同意，不纳入本补丁。

## 结论措辞

本补丁在“TRY_FMT 不再改写 `ctx->colmv_offset`、尺寸用 u64 并在赋 u32 前校验、三处默认/显式路径统一由 fill 计算”这一范围内，我未发现逻辑缺陷或状态半写；唯一存疑的是 0×0 打开路径，需要核对 `rkvdec_reset_coded_fmt()` 后才能定性。以上仅为代码复核结论，不代表任何硬件或解码功能通过验证。
