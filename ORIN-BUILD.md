# Zero3W 在 Jetson Orin AGX 上的构建（默认入口）

本机（x86）上的 Docker/QEMU 构建流程已过时，仅作历史保留，**默认不再使用**。
重型构建一律在 Orin 原生 arm64 容器执行。规则总览见仓库根 `AGENTS.md`。

## 远端与树

- SSH：`zyi@192.168.55.1`（密码不写入仓库；凭据见任务交接目录）。
- 隔离 Zero3W 源树：`/home/zyi/zero3w-build`（由本仓库 `zero3w` 分支
  `51f3c61` + 冻结白名单工作树快照 rsync 而来；两者分开核对，不假定
  字节一致）。
- 产物：`/home/zyi/zero3w-build/output/images/`。
- Orin 容器镜像：`orangepi:latest`（arm64 jammy）；历史 x86 容器
  `5e03b6989ea7` 只是保留现场，不是构建入口。

## 已验证的完整命令（缓存命中、不重编内核）

```bash
ssh zyi@192.168.55.1
docker run -d --name zero3w-native-build --privileged \
  -w /root/orangepi -v /home/zyi/zero3w-build:/root/orangepi \
  --entrypoint /bin/bash orangepi:latest \
  -c 'git config --system --add safe.directory "*" || true; \
      exec env IGNORE_UPDATES=yes ./build.sh a733-noble-desktop \
      CTHREADS=-j4 CLEAN_LEVEL=oldcache PROGRESS_LOG_TO_FILE=yes'
docker logs -f zero3w-native-build
```

- 一次一个大构建；`CTHREADS=-j4` 上限。
- `CLEAN_LEVEL=oldcache` 保留 rootfs 缓存与 debs；`IGNORE_UPDATES=yes`
  减少联网。preset `a733-noble-desktop`（Noble + GNOME，`DEST_LANG=en_US.UTF-8`）。

## 可复用材料（已核实）

- 1.0.2 内核/DTB/headers/u-boot debs（`output/debs/`，0031 补丁已入，
  vermagic `6.6.98-rt58-sun60iw2 SMP preempt_rt`）——**已验证且相关输入
  未变直接复用；只有已证实缺陷或相关输入变化才重新编译**。
- rootfs 缓存 `external/cache/rootfs/noble-gnome-arm64.f3b785cd….tar.lz4`。
- GPU vendor 材料 `external/cache/sources/sun60iw2_packages`（153M）与
  `external/cache/debs/arm64/`（wiringpi/overlayroot/usbmount/layout_switcher）。

## Orin 容器专项兼容（已在源树 `scripts/image-helpers.sh` 落修复）

容器 `/dev` 是隔离 tmpfs：`losetup -P` 在宿主 devtmpfs 创建的 `loopXpY`
分区节点不会出现在容器内（宿主 loop 模块 `max_part=0`，节点为 ext devt）。
`check_loop_device()` 已加 sysfs 回退：仅 `CONTAINER_COMPAT=yes` 且精确
`/dev/loopN[pM]` 路径，从 `/sys/class/block/<base>/dev` 读 major:minor
mknod，失败硬退出（字面函数隔离测试 8/8 通过）。不加载/修改宿主内核模块。

## 必备独立缓存：pvrsrvkm.ko（未来源同步不得遗漏）

GPU 内核模块 `pvrsrvkm.ko`（40,238,360 B，vermagic 须与内核一致
`6.6.98-rt58-sun60iw2 SMP preempt_rt`）**不在镜像内核 deb 内**，单独保存在
`/home/zyi/zero3w-build/.tmp/gpu_modules_sun60iw2/pvrsrvkm.ko`，另有备份：
`/home/zyi/.local/state/zcode-build-host/orangepi-build/lanes/zero3w-image/`
（handoff-orin-native-build.md §pvrsrvkm 有精确备份位置与校验）。从本仓库
重新同步 Orin 源树时必须一并恢复该文件，否则镜像缺 GPU 内核模块。

## 容器名预检与安全续建（不要无条件 docker rm -f）

历史成功容器名保留备查：`zero3w-native-build`（run3）、
`zero3w-locale-r2`（双文件 locale 修正版）。新开构建前先做预检，
然后用**新的唯一名字**起容器，完整命令可直接使用（无占位符）：

```bash
ssh zyi@192.168.55.1
# 1) Orin 是 arm64，容器镜像也必须是
uname -m; docker image inspect orangepi:latest --format '{{.Architecture}}'
# 2) 目标名字未被占用；同名字容器存在时看状态——active 则不要动它
NAME=zero3w-locale-r3   # 每次换成新的唯一名
docker ps -a --filter name="$NAME" --format '{{.Names}} {{.Status}}'
# 3) 独立输出目录（debs 用普通复制 cp -a 预填充，勿硬链接）
mkdir -p /home/zyi/zero3w-locale-r3/output
cp -a /home/zyi/zero3w-build/output/debs /home/zyi/zero3w-locale-r3/output/
# 4) 完整启动命令（独立 output bind 到 /root/orangepi/output，
#    不触碰旧镜像目录）
docker run -d --name "$NAME" --privileged \
  -w /root/orangepi -v /home/zyi/zero3w-build:/root/orangepi \
  -v /home/zyi/zero3w-locale-r3/output:/root/orangepi/output \
  --entrypoint /bin/bash orangepi:latest \
  -c 'git config --global --add safe.directory "*" || true; \
      exec env IGNORE_UPDATES=yes ./build.sh a733-noble-desktop \
      CTHREADS=-j4 CLEAN_LEVEL=oldcache PROGRESS_LOG_TO_FILE=yes'
docker logs -f "$NAME"
```

## 冻结输入与源重建

从本仓库重建 Orin 同步树的精确输入与校验见（注意：`lanes/…` 在托管状态根
`/home/zyi/.local/state/zcode-build-host/orangepi-build/` 下，不在仓库根）：
`lanes/zero3w-image/handoff-orin-native-build.md`（preset sha、白名单 patch、
10 个 deb md5、img-bxm sha、scp.fex 工作副本 sha256、pvrsrvkm 备份位置）
与 `lanes/zero3w-image/handoff-orin-whitelist.patch`（4 文件工作树 diff，
与冻结基线实证等同）。

## 已产出镜像（构建/静态验收层，未上板；候选状态诚实标注）

| 镜像 | 字节 | SHA256 | 状态 |
|---|---|---|---|
| `Orangepizero3w_1.0.2_…img`（locale-r2 终候选，`/home/zyi/zero3w-locale-r2/output/images/`） | 7,696,547,840 | `9c080a66…f15b5` | 双文件修正版构建（容器 `zero3w-locale-r2` Exit0 6min，healer 触发日志在案）；实测 legacy+modern 两文件 `LANG=en_US.UTF-8`、locale.gen 0 坏行、PAM 消费行在位、graphical.target 默认（无 /etc override）、0031 串=1、vermagic `6.6.98-rt58-sun60iw2 SMP preempt_rt`；canonical 16/16、R23 5/5（日志 `/home/zyi/zero3w-locale-r2/acceptance/`） |
| `Orangepizero3w_1.0.2_…img`（run3 旧候选，原样保留） | 7,696,547,840 | `a62d6d9b…9c8c` | Orin 批量只读验收实测：legacy `/etc/default/locale` `LANG=` 为空（PAM 消费者受害）、modern 正确——已被 r2 取代，不作为最终候选 |

语言（locale）事实以对真实候选镜像的两路径实读为准（2026-10-25 批量验收 +
r2 验收）：Zero 旧候选 a62d 为 legacy 空/modern 正确；A7Z 旧候选 38d 为
legacy 正确/modern 空。双文件版由官方 `update-locale --locale-file=…` 显式
写两份并在构建末尾硬断言；r2 两像快验均 rc=0。最终严格验收以独立
final-verification lane 入口为准（其 RESULT.md 见托管状态根
`lanes/final-verification/`）。

## 续接

- 状态/进度：`/home/zyi/.local/state/zcode-build-host/orangepi-build/`
  （`task-state.json`、`progress.md`、`reviews/`）。
- 验收脚本：Orin `/home/zyi/zero3w-build/acceptance/`
  （canonical `check-image-gpu.sh --board zero3w` + R23 locale +
  lane `accept-image.sh`）。
