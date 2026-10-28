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
