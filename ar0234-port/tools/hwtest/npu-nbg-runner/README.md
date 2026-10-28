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
