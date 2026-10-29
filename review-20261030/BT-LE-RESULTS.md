# Zero3W 蓝牙 LE 复核（2026-10-30 本地）

acl6 #11 / BlueZ 5.72 实测：`btmgmt find` 经内核扩展扫描路径成功发现多个 LE
设备；btmon 显示扩展扫描启用与关闭均 Success，未发传统扫描命令。测试前无活跃
蓝牙连接，结束后扫描关闭、临时进程与板端文件清理，原服务保持 active。
**撤回此前“固件缺少 scanner/central，必须更换固件”的定性。扫描已通过；
真实 LE central 连接建立仍未验证。**

传统 HCI LE Set Scan Parameters / Enable（含关闭）在本次状态下均返回
0x0C Command Disallowed，并且都有 Command Complete；此前“无完成事件”
的结论不成立。支持命令表也声明这些命令可用，旧解码映射错误。0x0C 的具体状态
原因尚未证明；不能从中推断厂商永久禁止，也未通过复位控制器验证传统/扩展命令
状态切换。当前正常的 BlueZ 扫描无需产品代码或固件变更；直接使用传统 HCI
命令的其他程序仍可能受此限制。

原始 `bt-cmds.txt` 只保存了 Supported Commands 响应，没有旧扫描事件。
新证据在 `/home/zyi/.local/state/zcode-build-host/a733-codex-20261030T1740Z/ce-followup/bt-review/`：
`raw-btcmds-full.log` 为 BlueZ 完整解码；`btscan-test.log`、`btext-test.log`、
`btmgmt-find.log` 为有界会话记录。扩展扫描参数的第一次手写原始请求有格式错误，
返回 0x12；不能算参数设置成功。随后内核/BlueZ 正常扫描成功的证据独立成立。
早期 `btmon-decode.log` 未得到有效解码，不作为通过证据。

内核源码交叉核对：`include/net/bluetooth/hci_core.h` 的 use_ext_scan()
检查 commands[37] 的 0x20 与 0x40 两位，并排除 BROKEN_EXT_SCAN quirk。
不把能力位图、广播发现扩展为配对、GATT、音频/HID、长期稳定性或真实连接验收。
