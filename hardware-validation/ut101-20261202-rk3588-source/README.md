# UT101 上的 Orange Pi 5 历史源码

2026-12-02 从 UT101 的 `~/Desktop/orangepi5-build` 导出。每份补丁独立对应表里的上游提交。
这些是历史工作树快照；用于复现、对比和移植。

| 补丁 | 上游基线 | 文件数 | SHA-256 |
| --- | --- | ---: | --- |
| [linux-6.1-orangepi5.patch](linux-6.1-orangepi5.patch) | [f6eedab0cbe9b4be3f855661a0a7e7008812d40a](https://github.com/orangepi-xunlong/linux-orangepi/commit/f6eedab0cbe9b4be3f855661a0a7e7008812d40a) | 183 | `00071f855fa9e16c6c569498f647e1a67a7d89f2d7bd2c40647d42151f780b55` |
| [linux-6.12-official-bsp.patch](linux-6.12-official-bsp.patch) | [470f9dccbdc42e7b8a824d0a5c5640a10e9457d2](https://github.com/rockchip-linux/kernel/commit/470f9dccbdc42e7b8a824d0a5c5640a10e9457d2) | 9 | `54eb142c849483102aeeb4ddd1861b04f90fb33072e71e28dfb4131374b1868e` |
| [linux-6.12-develop.patch](linux-6.12-develop.patch) | [470f9dccbdc42e7b8a824d0a5c5640a10e9457d2](https://github.com/rockchip-linux/kernel/commit/470f9dccbdc42e7b8a824d0a5c5640a10e9457d2) | 3 | `aebf563ec5eb5f33ccb76a81d25b9fbe0bd4d55fb446288d1788cbf3e615fbe4` |

- `linux-6.1-orangepi5` 来自 `kernel/orange-pi-6.1-rk35xx`，包含 `localversion-rt`。
- `linux-6.12-official-bsp` 来自 `output/official-bsp612-20261029/kernel`。
- `linux-6.12-develop` 来自 `output/develop612/kernel`，与 `output/develop612-cfgA-tree/kernel` 的源码差异相同。

在上游基线的干净检出中，可用 `git apply --check /path/to/snapshot.patch` 检查，
再用 `git apply /path/to/snapshot.patch` 应用。归档时在独立 Git 索引中回放了每份补丁，
并核对回放结果与导出树完全一致。范围为实际源码改动，不包含 `.rej`、`.orig`、镜像和构建缓存。

旧 MPP 源码树的三个改动已经由
`hardware-validation/mainline612-hw4/patches/mpp-1.1.0-*.patch` 逐字覆盖。
