# 交接：OPI5 STMMAC=m 内核上板收尾（✅ 100% 完成）

生成：2026-10-19 01:50 · 前序会话：STMMAC=m 内核重编+上板+原生主站验证
**收尾完成：2026-10-24** —— 串口通道重推 regression.sh + ecat_full_test.c
（重启清了 /tmp），板上 gcc 重编测试程序，`ecat-native start` 后全链路回归
**PASS=12 FAIL=0**（全程记录 `regression-final.log`），`ecat-native stop` 后
eth0 恢复 UP。项目根：`/home/zyi/Desktop/orangepi5-build`（git 分支 orangepi5）

---

## 一、任务目标与完成度

目标：把 BSP 内核的 STMMAC 驱动从内置（=y）改成模块（=m），重编、上板安装，
并在 =m 内核上验证 IgH 原生 EtherCAT 主站（ec_dwmac_rockchip）全链路。

**已完成 100%**：内核已上板运行、主站已在 =m 内核上原生运行，
2026-10-24 板上 12 项全功能回归 PASS=12 FAIL=0（两个从站：EYOU_ServoModule
+ HI15 设备），收尾改动已随本文档提交。

> 备注：`ecat-native stop` 后 eth0 MAC 显示 `:ec` 是预期——stock rebind 一次
> 递增；主站恒用 serial 派生的 `:eb`（见 ecat-native 脚本头注释），勿改。

---

## 二、已完成并实测确认的事实（勿重复验证）

1. **内核重编**：`userpatches/linux-rockchip-rk3588-current.config` 中
   `STMMAC_ETH/STMMAC_PLATFORM/DWMAC_ROCKCHIP`=m，`DWMAC_ROCKCHIP_TOOL` 是
   bool（随 dwmac-rk.ko 编入，保持 =y 正确），`DWMAC_GENERIC` 显式 =m。
   构建：docker `orangepi:latest opi5-rt-full BUILD_OPT=kernel`（ccache ~1 分钟，
   日志 `build-stmmac-m.log`）。产物 `output/debs/linux-{image,dtb,headers}-current-rockchip-rk3588_1.2.4_arm64.deb`，
   旧内核备份在 `output/debs-backup-20261018/`。

2. **内核已上板运行**（SSH+dpkg 通道，网线插主机 enp44s0 时）：
   `uname -r = 6.1.99-rt36-rockchip-rk3588`，`lsmod` 有
   `dwmac_rockchip + stmmac_platform + stmmac` 三个模块（=y 旧内核为 0）。
   开机 eth0 经 OF 别名自动加载，无异常。

3. **⚠️ 关键副作用**：装同版本内核 deb 会**覆盖 `/lib/modules/<同版本>/` 整个
   目录，抹掉板上手工安装的 IgH 模块**。已在板上重装（三连命令见 §四），
   `ec_master.ko`/`ec_dwmac_rockchip.ko` 已回到
   `/lib/modules/6.1.99-rt36-rockchip-rk3588/ethercat/`。**以后每次重装内核
   deb 都必须重跑这三条**（尚未写入 finisher 脚本，手动做）。

4. **原生主站在 =m 内核上已验证运行**：`ecat-native start` rc=0，
   `ethercat master`：Phase Idle，Main `00:00:a4:0a:65:eb` **attached**、
   Link UP——=m 模块形态下原生 DMA 接管链路完整工作。
   `ecat-native` 的 unbind/rmmod 步骤在 =m 下第一次真正生效
   （=y 时代 rmmod 是失败走 unbind 兜底的）。

5. **串口协议经验**（详见 `ethercat-igh/README.md` 串口节）：FIQ debugger
   console 禁止灌二进制；每 tty 会话 ~181 块（~141KB）持续 TX 后整体卡死
   （内核级，只能重启接收器会话）；v4 窗口化协议已实现在
   `finish_install.py` 的 `xfer()` + 板上 `/tmp/rx2.py`（append 续传）。

---

## 三、⚠️ 交接时刻的板子状态（第一件事：恢复通道）

- 板子上 **EtherCAT 主站正在运行**（前次 `ecat-native start` 成功）→
  eth0 被接管 → **SSH 不通**（`No route to host` 正常）。
- 串口适配器 `/dev/ttyUSB0` 已从主机拔掉（插网线时碰掉）→ 串口也不通。
- 板子本身健康（主站 Idle 运行、从站线缆待确认）。

**恢复二选一**：
1. 板子**断电重启**（推荐，30 秒）：主站不会自启（ethercat 服务 disabled，
   udev 已被 `/etc/modprobe.d/ecat-native-blacklist.conf` blacklist 挡住），
   重启后 eth0 自动回来（OF 别名加载模块已验证）。
2. 把串口适配器插回主机 USB（→ `/dev/ttyUSB0`，1500000 8N1）。

网线保持插在主机**板载 enp44s0** 上（主机侧 `nmcli con up static-172` =
10.0.0.1/30；板子=10.0.0.2/30；SSH 公钥免密）。
注意：主机两个 USB 网卡（enx0e0fce429b0c/e）是 Jetson 的 gadget 口，与板子无关。

---

## 四、剩余任务清单（按序执行）

```bash
# 0) 恢复通道后确认 SSH：
ssh orangepi@10.0.0.2 'uname -r && lsmod | grep -c dwmac'   # 期望 rt36 + 3

# 1) 从站确认（上一次检查 Slaves: 0，插网线时可能碰掉了 PHU20 的电源/网线，
#    物理检查后应自动枚举）：
ssh orangepi@10.0.0.2 '/usr/local/bin/ethercat slaves'
#    期望: 0  0:0  PREOP  +  EYOU_ServoModule

# 2) 启动主站并跑 12 项全功能回归（约 3 分钟）：
ssh orangepi@10.0.0.2 'echo orangepi | sudo -S /usr/local/sbin/ecat-native start'
#    ⚠️ 此刻起 SSH 断连（单网口板固有代价）——后续步骤要么走串口
#    （finish_install.py 里的 Board 类），要么先跑回归再停主站。
ssh orangepi@10.0.0.2 'sudo sh /tmp/regression.sh 20'   # 期望 PASS=12 FAIL=0

# 3) 停主站恢复 eth0：
ssh orangepi@10.0.0.2 'echo orangepi | sudo -S /usr/local/sbin/ecat-native stop'
ssh orangepi@10.0.0.2 'ip -br addr show eth0'   # 期望 UP，MAC 00:00:a4:0a:65:eb

# 4) 收尾：
#    - README/HANDOFF 补一条"内核 deb 重装会抹掉板上 ec 模块，须重跑三连"
#      （ethercat-igh/README.md + HANDOFF-OPI5-RT.md）
#    - git commit（含 finish_install.py/finish_ssh.py/rx2_board.py/文档）
```

**若走串口**：`python3 /home/zyi/Desktop/orangepi5-build/finish_install.py`
（幂等；Board 类提供 connect/run_checked/run；从站确认/回归也可用它逐条跑，
命令须经 `run_checked`，串口会随机丢字符）。

---

## 五、关键文件与速查

| 文件 | 作用 |
| --- | --- |
| `finish_ssh.py` | SSH 通道收尾（scp 3 deb + dpkg + 重启 + 验证 + 回归），exit 3=通道未就绪 |
| `finish_install.py` | 串口通道（v4 窗口化协议 + 断点续传 + 验证回归） |
| `finish-install.log` | 全过程日志（找 `ALL DONE` / FINISH REPORT） |
| `output/debs/` + `output/debs-backup-20261018/` | 新内核 deb / 旧内核回退 |
| `ethercat-igh/README.md` | IgH 主站使用/踩坑/串口协议全部经验 |
| `HANDOFF-OPI5-RT.md` | RT 内核与整机历史交接 |

板上：`~/ecat-build/src`（ec 模块源码）、`/usr/local/sbin/ecat-native`、
`/usr/local/bin/ethercat`、`/etc/ethercat.conf`（MASTER0_DEVICE=00:00:a4:0a:65:eb）。

## 六、环境事实（防重复踩坑）

- 主机 USB 网卡是 Jetson gadget 口（0955:7020），**不是** OPI5。
- `ecat-native start` 必然断 SSH（单网口板）；恢复靠串口或 `ecat-native stop`。
- FIQ 串口控制台**禁止灌二进制**（内核卡死只能断电救）；详见 README 串口节。
- cron 自动化已全部删除（此前触发是队列残留）；`/tmp/opi5_finish.done`
  标记已删（finisher 可重跑验证）。
- 旧内核回退：`sudo dpkg -i output/debs-backup-20261018/linux-image-*.deb`
  （同样会抹 ec 模块，重装后记得重跑三连）。
