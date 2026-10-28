# npu-nbg-runner — 通用 NBG NPU 执行器（自包含 demo）
来源背景：vendor /opt/yolov5/yolov5 demo 对其 1in/3out 模型 resize 断言崩溃（内部 dims 解析
失败，闭源无源码）；本工具以 VIPLite 官方 API（项目 hwapi/board-include/vip_lite.h 同源头）
提供可复现的真实 NPU 执行：任意输入/输出数量、真实 query 形状+量化、prepare（**必须在
set_input 前**，缺失报 status -9）、单次计时、全输出 dump+统计。
## 构建（板端原生）
g++ -O2 -I<vip_lite.h 所在目录> nbg-run-file.cpp -o nbg-run-file -lNBGlinker -lpthread
（rc 必须直取；产物 ELF/size/sha 记录）
## 运行
./nbg-run-file <model.nb> <input.raw> [dumpdir]   # dumpdir 需预先存在
输入：raw 张量字节（形状/量化以运行时 query 打印为准；多输入时 <input.raw>.in0/.in1…）
输出：stdout 全量形状/量化/统计 + dumpdir/npu_out_N.bin（逐字节 NPU 原始输出）
## 已验证（Zero3W/A733, VIPLite 2.0.3.2, 2026-10-28）
yolov5.nb：in[640,640,3,1]uint8 quant(1/255,zp0)；vip_run_network 26.7-26.8ms；3 输出
[85,80/40/20,²,3] 4B 元素全 dump；黑图对照证明输入敏感。
## 限制（如实）
仅执行网络+dump 原始输出；**不做 YOLO 后处理 decode**（vendor 闭源后处理的 bbox 通道排列
未破解；obj/cls 通道 C2 平面布局已证，planar-RGB 输入结构最强）。模型/测试图来自厂商
/opt/yolov5 原包（external/cache/sources/sun60iw2_packages/npu 同源）。
## cvabi-wrap.c — 修复原 vendor /opt/yolov5/yolov5（同目录）
根因（gdb 实证）：vendor 二进制旧 OpenCV 头 ABI（Size/Rect 按隐藏指针传参）vs 系统
libopencv 4.5 按值——resize/rectangle 两处断言崩溃。本 per-process LD_PRELOAD shim
拦截两个 mangled 符号做指针→按值重组（无全局 .so/库改动、原二进制不动）。

### v4（2026-10-28，CODEX 审核 NPU-ABI-AUDIT.md 后实现；源码 SHA 367ae1da…）
另两个旧↔新 ABI 断点（双侧反汇编实证，vendor 5cdd2677…/imgproc 686a8558… 均与 pin 同字节）：
- **getTextSize 返回值**：vendor 传隐藏 sret 于 x8、丢弃 x0、事后读 *x8；新库 packed 于 x0 返回且
  从不写 x8 → vendor 读到未初始化栈（=全部标签矩形垃圾/3-of-10 PNG 离群的唯一来源）。
  修复=纯 asm entry（在任何 C prologue 前 x8→x4、x30→x5，x0..x3/d0 不动，tail-branch）+ hidden
  noinline helper：转发真实 Size 并恰好 8 字节容错写回调用者 x8 槽；失效 exit(94) fail-closed。
  不用 >16B struct 返回法（会整块覆盖 *x8 连带 vendor 帧内 baseLine int）。
- **putText Point 参数**：vendor x2=&Point，新库按 packed 解包（low32=x,high32=y）→ 文字原点=
  被截断栈地址，所有历史输出从未有文字。修复=同名 C wrapper（寄存器布局两ABI一致，仅 x2
  指针→packed 转换）；Scalar 两侧均在 x4 按引用（scalarToRawData 实证），不动；失效 exit(95)。
- entry 反汇编合同（gcc-13 -O2 实编）：`bti c; mov x4,x8; mov x5,x30; b cvabi_gts_helper`，
  符号 GLOBAL FUNC 16B 对齐；`bti c` 在非 BTI 映射上为 NOP，BTI 使能构建亦安全。
- current-ABI 调用者：getTextSize 原样 packed 返回（不写未知 x8）、putText x2 透传——语义不变。

**v4 shim 编译**（Orin aarch64 受控编译后定新 SHA，再更新 installer/makepkg/finalizer/updater pin）：
```
gcc -O2 -fPIC -shared -o cvabi_wrap.so cvabi-wrap.c -ldl -lpthread
```

**native current-ABI 参考回归（nabi-cvabi-test.cpp）**：
```
g++ -O2 -Wall -o nabi-cvabi-test nabi-cvabi-test.cpp $(pkg-config --cflags --libs opencv4)
# 语义 stdout 确定性（无ASLR）；身份/maps/逐dump状态在 stderr（逐run证据，不做raw diff）
./nabi-cvabi-test                                > /tmp/nabi-plain.out 2> /tmp/nabi-plain.err
LD_PRELOAD=$PWD/cvabi_wrap.so ./nabi-cvabi-test  > /tmp/nabi-shim.out  2> /tmp/nabi-shim.err
diff /tmp/nabi-plain.out /tmp/nabi-shim.out      # 必须为空（rc0）；失败断言行也会出现在stdout
# 字节级主oracle：14个固定dump名逐一cmp（禁止空glob当PASS；缺文件/空文件=程序rc3）
NABI_DUMP_DIR=/tmp/nabi-plain ./nabi-cvabi-test                 2> /dev/null
NABI_DUMP_DIR=/tmp/nabi-shim  LD_PRELOAD=$PWD/cvabi_wrap.so \
    ./nabi-cvabi-test                                           2> /dev/null
for n in normal origin0 negative edge outside t2b_normal t2b_origin0 \
         t2b_negative t2b_edge t2b_outside t3_resize_fx t4_resize_size \
         t5_rect_outline t6_rect_filled; do
    cmp /tmp/nabi-plain/$n.bin /tmp/nabi-shim/$n.bin || echo "CMP-FAIL $n"; done
# stderr 用途（每run保留，不diff）：shim .err 必须出现预期 [cvabi] getTextSize/putText 行；
# 对两个 .err 中列出的 libopencv 路径逐run sha256sum 记录。
```
- **默认label非杜撰**：= vendor 实际绘制格式 `sprintf("%s %.1f%%", classname, prob*100)`
  （提取自 pinned vendor .rodata 0xc340，sprintf callsite 0x40cc–0x40e0；观测 run 取
  "dog"/0.87 → `dog 87.0%`）。argv[1] 可覆盖文本做附加用例（plain/shim 两次必须同参）。
- **身份诚实（CODEX-NATIVE-HARNESS-REVIEW 1/2）**：版本/加载路径/逐dump状态全部走 stderr
  （含ASLR地址与 [cvabi] 逐run日志 → raw stderr 不做diff）；stdout 只含确定性语义输出。
  仅当加载的 core/imgproc SHA == 板 pin（89641cd0/686a8558）才可引用为 vendor 几何参考；
  对发行版 OpenCV 的运行只证 current-ABI passthrough 等价，报告须注明模式。钉扎库模式用
  LD_LIBRARY_PATH 指向 pin 库的 staging 副本，**绝不替换系统库**。
- **dump 失败=非零退出**：路径截断/打开失败/short write/flush-close 错误 → stdout 出现
  `A dump … FAIL(…)` + rc2；固定14名 manifest 缺失/空文件 → rc3；断言失败 rc1。
  rc 语义：0=pass 1=断言失败 2=dump IO失败 3=manifest不完整。
- 覆盖：T1 getTextSize（font0/0.5/thick1，vendor 同参，Size+baseline）、T2 putText 渲染
  全字节 FNV（标准 FNV-1a 64 常量；诊断用，主oracle=stdout diff+dump cmp）、T2g normal
  点几何 bbox 断言（由 T1 extent 推导，抓静默平移）、T3 resize Size(0,0)+fx/fy→160x120
  断言、T4 Size(64,48)、T5/T6 rectangle 描边/填充。
**old vendor ABI 回归**：exec lane 真板 10×非方(dog.jpg)+3×方(dog_640_640) 串行，新 shim 下预期
10/10+3/3 确定性、全输出含正确文字几何（与 native getTextSize 参考对拍），NPU 检出坐标/置信度
与旧基线不变；旧 90cdd734/6bdd685e 缺文字属受损渲染，不再作金标（PNG hash 允许变化）。

**v3 硬化**（CODEX-CVABI-SHIPPING-REVIEW-v2）：全部远端读经 **process_vm_readv**（含诊断，
零裸解引用）；caller **钉扎**=ctor 验证 /proc/self/exe==vendor 路径，未匹配一律 CURRENT
透传（fail-closed）；3 个"异常"Rect 已定性=同 exe old-ABI 标签背景填充（t=-1,h=132，
w 为 vendor 未初始化值）→ **忠实转发**（Scalar 指针保留、无跳过/无 NULL）；无效指针=
诊断 exit(92/93) 不假 PASS。**回归**：真 arm64 current-ABI 客户端（/root/nabi，板端
libopencv-dev 4.6 构建，readelf AArch64）Size(0,0)+fx/fy→160x120、Size(64,48)、Rect+非
NULL Scalar——plain 与 shim 结果一致 rc0；vendor 双输入 rc0，输出 6bdd685e 与 v1 已验收
逐字节一致（三路径收敛=语义中性证明）。
```
gcc -O2 -fPIC -shared -o cvabi_wrap.so cvabi-wrap.c -ldl -lpthread
cd /opt/yolov5 && env LD_PRELOAD=$PWD/cvabi_wrap.so \
    ./yolov5 model/yolov5.nb input_data/dog_640_640.jpg   # 或 dog.jpg（非方形同样通过）
```
实测（Zero3W, 2026-10-28）：RC=0，官方 pre/NPU/post 全链路，
dog 82-87% / truck|car 54-69% / bicycle 47-49%（经典样张），result.png 由 app 重绘。
证据：zero3w-hardware/evidence/117-*（含 gdb ABI 实录与标注图）。

## yolo-launch.sh v2.1 — 固定身份 launcher + 用户私有 workspace + rc0 输出契约
（2026-10-28 源码轮，含 Codex-NPU-REVIEW-1 修正）
v1（63a39a7…）`cd /opt/yolov5` 后 vendor app 固定向**cwd 相对** `result.png`
（strings 实证：pinned vendor exe 5cdd2677… 中唯一裸相对文件名就是 result.png；
%s.input_N/%s.output_N 由参数派生且 2 参 CLI 实测不触发——vendor 目录无 *.txt），
普通用户对 root 属主 /opt/yolov5 无写权限 → permission denied。**且真板审计
（exec lane INITIAL-AUDIT）：vendor rc=0 不代表成功——imwrite 失败仍 rc0**（检出
3 目标但 result.png 写入失败）。
v2.2（e691e95a…；v2=f1fae15f… 为 Codex 二审前版、v2 初=17f87e49… 均为历史）：
- **相对 YOLO_OUT_DIR 修复（Codex 二审）**：relative override 在 mktemp/chdir
  之前按 caller cwd canonicalize 为绝对 BASE（fail-closed）；否则 cd 进 run
  目录后失败清理 `rm -rf $RUN` 会按错误 cwd 解析而泄漏真实目录。回归 T16
  （relative 成功：locator 绝对+产物真实存在）与 T17（relative 失败：实测原始
  run 目录已删、无泄漏）覆盖。
- **rc0 输出契约收紧**：非空普通 result.png 检查现在**拒绝 symlink**（-L，
  T18：rc0+符号链接输出 → rc65 + 清理），契约只认 workspace 内用户属主普通文件。
- 其余同 v2.1：vendor 相对参数优先（v1 真实语义）、相对 SHIM_SO 预先规范化、
  无递归 chmod、pin 不变。
- 每次 run 在 `${YOLO_OUT_DIR:-$HOME/yolov5-runs}` 下 `mktemp -d` 建 0700 私有
  run 目录并 cd 进去：result.png 落在其中（用户属主）；并发 run 天然隔离；
  workspace 路径打到 **stderr**（stdout 保持 app 原样），结果可定位。
- **rc0 输出契约**：vendor rc==0 且调用形如文档化 ≥2 参推理时，工作区内必须
  出现**非空普通文件 result.png**，否则判为误导性成功 → rc=65 + 清理；无参
  help/error 调用不受此检查约束。
- 参数语义（**vendor 相对优先 = v1 真实语义**——v1 先 cd 再解析；冲突时
  vendor 赢，文档化；caller-cwd 仅作 vendor 无此项时的 fallback；绝对路径照旧）。
  相对 SHIM_SO 覆盖在任何 cwd 变更**之前**规范化（vendor 相对优先 = v1 行为，
  cwd fallback 已文档化；解析不出则保持字面路径并被 -f 检查明确拒绝）。
- 失败清理：任何非零结果（vendor rc≠0 或 rc65）删除该 run 目录（YOLO_KEEP=1
  保留），rc 原样透传；rc=0 保留 workspace。清理用 `rm -rf` 于唯一 0700 用户
  属主目录——**无递归 chmod**（symlink 仅删链接本身，目标不触碰）。信号行为
  不做未测声明（前台子进程，交互信号照常达前台进程组）。
- **身份 pin 不变**：vendor exe + OpenCV core/imgproc 全 SHA256 每次 run 前校验，
  mismatch rc1 不启动；shim 缺失 rc1。ABI shim（cvabi-wrap.c/edb9a654…）与
  vendor/OpenCV/shim 三包 pin 均未改动。
**Host fixture 回归**（`test-yolo-launch-fixture.sh`，host-only，模拟 launcher
路径/workspace/清理/pin/输出契约行为，假 vendor 目录按真板观察语义建模 + 临时
sed 副本，不触真板、不碰 /opt/yolov5、无任何 NPU 实测宣称）：20 项 PASS /
0 FAIL rc0（两个不同 cwd 各一轮）——vendor 相对参数+rc0+输出在 workspace、
0700 私有、caller-cwd fallback、冲突 vendor 优先、字面/空参透传、失败 rc 透传
+清理、YOLO_KEEP=1、**rc0 无输出 → rc65**、无参 rc1 不受输出检查、并发隔离、
pin 篡改 fail-closed rc1、shim 缺失 rc1、绝对参数不变、相对 SHIM_SO vendor 相对
解析（v1 兼容）、未解析 SHIM_SO 明确拒绝。
**待真板项**：普通用户实跑 `yolo-launch.sh model/yolov5.nb input_data/dog.jpg`
rc0 且 result.png 落 `$HOME/yolov5-runs/run-*/`；permission denied 场景（原
INITIAL-AUDIT 复现条件）下现应 rc65 而非误导 rc0；真 NPU 输出与 v1 已验收基线
（dog 6bdd685e… 逐字节一致）比对。
**打包联动**：finalize-rc-image.sh LAUNCH_SHA 已同步 e691e95a…（当前契约）；
63a39a7/17f87e49 为历史记录不再用于任何新校验。旧 cvabi-shim-pkg-v3 tar
（369061d9…，内含 63a39a7 launcher）对新 finalizer **故意 fail-closed**——需在
Orin 用 make-cvabi-shim-pkg.sh 重打 v4 包（cvabi_wrap.so 不在本机源树，本机不可
重打），新包须真板验证后才算交付。

## v4 shim 正式 pin ce597494…（2026-10-28T17:42:44Z 建立产品 pin；证据口径同日 rev2 修正）
exec 的 NPU-V4-CANDIDATE-RESULT 与 NPU-V4-NATIVE-RESULT 全文已过审：**A/B/C 全
PASS**——(a) 旧 vendor 二进制 13 次确定性运行（文字正确、零垃圾 rect）；(b)
native 参考/14 名 raw 逐字节 cmp = **harness 合成 Mat + 三个 exact label**、以
发行版/vendor 库为准的参考对照（shim==native），**不是** dog 照片整图 native
oracle；(c) 两张 dog 输入图对应 **B 阶段 10+3 次真实 vendor 推理**，整图输出
full hash 分别为
`64d7acd8727d082583518072137e1cfb1bd6f4b5d699ac39e332bfe65a8a948a`（dog.jpg）/
`4148e35804c045f0957f46ff662dab952392d88285cb734b6e0539e14af293bb`
（dog_640_640.jpg）。正式产品 pin 由 edb9a654… 更新为
**ce597494b08b82e2de7ea26633f386e055785f20effbc3c3dbb0f71c706e1780**（源码
**SHA** cvabi-wrap.c 36249fc33492d2eeb046dbe59728aa60ae6a59bb395d1837db8cc06c69d268b3；
编译环境=Orin 旧 `orangepi:latest` 容器 **Ubuntu 22.04 / gcc 11.4 / glibc 2.35**，
非 Noble：getTextSize x8-sret 返回修复（asm 入口 trampoline）+ putText
packed-Point 修复）。
同步更新：install-cvabi-shim.sh / make-cvabi-shim-pkg.sh（新默认包名
cvabi-shim-pkg-v5；可复现归档=排序成员+固定 mtime/owner/group/numeric-owner+
规范化 stage mode+gzip -n，SOURCE_DATE_EPOCH 仅为**归档元数据**非构建时间声明）/
finalize-rc-image.sh / qa-rc-image.sh（新增 kernel dpkg Version==exact KDEB
Version、launcher full sha pin、CONFIG_TMPFS_POSIX_ACL=y 三查）/
repair-private-payload-qa.sh 及 QA README。**不变**：yolo-launch.sh 仍
e691e95a…；vendor 5cdd2677…/core 89641cd0…/imgproc 686a8558… immutable；
scripts/rc/ce4_image_updater.py 的 LAUNCHER_PIN_TABLE[SHIM_REL] **保持
edb9a654…**（那是 CE4 前置基线 pin，new-shim 声明参数负责写后 ce597）。
历史记录保留：edb9a654… 为上一代产品 pin（117/120/122 证据）；**369061d9… 是
v3 包**（非 v4；实际 v4 包 hash 以交付记录 c574… 为准）；各历史 tar/SHA 不
覆盖。新 v5 包由 exec 在 Orin 用 make-cvabi-shim-pkg.sh 生成（复用已验证
二进制，不重编；tar 实际 SHA 生成后实测）；A7Z 仍未上板。
