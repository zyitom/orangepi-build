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

## yolo-launch.sh v2 — 固定身份 launcher + 用户私有 workspace（2026-10-28 源码轮）
v1（63a39a7…）`cd /opt/yolov5` 后 vendor app 固定向**cwd 相对** `result.png`
（strings 实证：pinned vendor exe 5cdd2677… 中唯一裸相对文件名就是 result.png；
%s.input_N/%s.output_N 由参数派生且 2 参 CLI 实测不触发——vendor 目录无 *.txt），
普通用户对 root 属主 /opt/yolov5 无写权限 → permission denied。
v2（17f87e49…）修复方式（**不 chmod/chown vendor 树、无 root-only 变通、仍仅
per-process LD_PRELOAD**）：
- 每次 run 在 `${YOLO_OUT_DIR:-$HOME/yolov5-runs}` 下 `mktemp -d` 建 0700 私有
  run 目录并 cd 进去：result.png 落在其中；并发 run 天然隔离；workspace 路径
  打到 **stderr**（stdout 保持 app 原样），结果可定位。
- 参数语义（保持 v1 调用兼容）：逐参判断——cwd 下已存在 → 按用户本地文件
  absolutize（用户自己的文件优先）；否则在 /opt/yolov5 下存在 → vendor 相对
  形式（`model/yolov5.nb input_data/dog.jpg` 照旧可用）；其余字面透传（flag、
  空参不动）。v1 等价于"cd 后按 cwd 解析"，新调用方写绝对路径亦完全支持。
- 失败清理：vendor rc≠0 时删除该 run 目录（YOLO_KEEP=1 保留），rc 原样透传；
  rc=0 保留 workspace。v1 的 exec 改为前台子进程以支持清理（交互信号行为不变）。
- **身份 pin 不变**：vendor exe + OpenCV core/imgproc 全 SHA256 每次 run 前校验，
  mismatch rc1 不启动；shim 缺失 rc1。ABI shim（cvabi-wrap.c/edb9a654…）与
  vendor/OpenCV/shim 三包 pin 均未改动。
**Host fixture 回归**（`test-yolo-launch-fixture.sh`，host-only，模拟 launcher
路径/workspace/清理/pin 行为，假 vendor 目录 + 临时 sed 副本，不触真板、不碰
/opt/yolov5、无任何 NPU 实测宣称）：12 项 PASS / 0 FAIL rc0——相对参数
absolutize+rc0、result.png 落 workspace 而非用户 cwd、workspace 0700、用户本地
同名文件优先、字面参数透传、失败 rc 透传+workspace 清理、YOLO_KEEP=1 保留、
并发隔离、pin 篡改 fail-closed rc1、shim 缺失 rc1、绝对参数不变、空参透传。
**待真板项**：普通用户实跑 `yolo-launch.sh model/yolov5.nb input_data/dog.jpg`
rc0 且 result.png 落 `$HOME/yolov5-runs/run-*/`（Codex 审核后再上板）。
**打包联动**：finalize-rc-image.sh LAUNCH_SHA 已同步 17f87e49…；旧
cvabi-shim-pkg-v3 tar（369061d9…，内含 63a39a7 launcher）对新 finalizer **故意
fail-closed**——需在 Orin 用 make-cvabi-shim-pkg.sh 重打 v4 包后才能进新一轮
finalize（cvabi_wrap.so 不在本机源树，本机不可重打）。
