# VIN 0006 补丁可重放修正（2026-10-30 本地）

Zero 与 A7Z 的旧 0006 完全同体。固定基线 `2ac08e8c7` 在 MAX_IN_HEIGHT 后已有
SUN65IW1 TDM 定义块，旧补丁却要求直接出现 sunxi_isp_formats，导致首 hunk 无法精确匹配。
本次仅把该 hunk 的三行尾上下文改为基线实际存在的 TDM 定义；所有增删代码与其他 hunk
保持原样，沿用 A7Z `13d4003` 已验证的修正。没有部署内核、替换模块或重新声称板验。

本机仅做轻量源码补丁检查：从固定 Git 对象提取 0006 涉及的文件，前序 0003 VIN、
0005 VIN 各以 GNU patch `--fuzz=0` 应用成功，随后旧 0006 dry-run rc=1、新 0006
所有 hunk dry-run rc=0。检查了字典序更早补丁的路径交集；触碰这些文件的前序补丁
仅有上述两项。本检查不是 Zero 完整补丁链或新 Image 的构建验收。

原补丁、提取源码与两次 dry-run 日志保存在
`/home/zyi/.local/state/zcode-build-host/a733-codex-20261030T1740Z/zero-0006-replay/`。
A7Z 的完整 38 补丁干净重放与编译另有独立记录。
