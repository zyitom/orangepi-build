# Orange Pi Zero 3W（A733）官方硬件资料

来源：Orange Pi 官方下载的 Zero 3W 资料包（版权归深圳市迅龙软件有限公司 / Shenzhen Xunlong Software），
2026-10-11 放进仓库作参考。文件名改成了英文，原名见下表。

| 文件 | 原名 | 内容 |
|---|---|---|
| `OPi_Zero3W_V1.2_schematic.pdf` | `OPI ZERO 3W V1_2_原理图.pdf` | 原理图 V1.2，18 页 |
| `OPi_Zero3W_V1.2_placement.pdf` | `OPi_ZERO_3W_V1_2-位号图.pdf` | 元件位号图（找测试点、飞线） |
| `OrangePi_Zero3W_A733_user-manual_v1.0.pdf` | `OrangePi_Zero3W_A733_用户手册_v1.0.pdf` | 官方用户手册 v1.0，262 页 |
| `pcb/OPi_Zero3W_V1.2_TOP.dxf`、`BOT.dxf` | `OPi ZERO 3W V1_2_TOP/BOT.dxf` | 板框与孔位（做外壳） |

## 原理图常用页

| 页 | 内容 |
|---|---|
| 9 | SoC GPIO 分配（PD/PE/PK/PL 各组复用与网络名） |
| 10 | USB / PCIe / combo PHY |
| 16 | **PCIe：16 针 FPC 座（FPC16-BOT）** |
| 18 | **40-pin 排针（EXT I/O）** |

## 据此核对过的结论（2026-10-11）

- **E902 的 S_SPI 引不到 40-pin**（`e902/doc/e902/PINOUT-40PIN-ZERO3W.md` 第三节）：确认。40-pin 上只有
  PL2/PL3（16/18 脚，SCPU-TX/RX = 小核串口）和 PL5（27 脚）/PL4（28 脚）（S-TWI2），没有 PL6/PL7；PL7 的网络是 `PWM_LED1`。
- **板子引出了 PCIe**（第 16 页 FPC 座：PCIe x1 TX/RX、REFCLK、VCC-5V、`PCIE_PWREN_H`、`PCIE-WAKEn`、
  `PCIE-CLKREQn`、`PCIE-PERSTn`），所以板级 DTS 不能直接关 `pcie_rc`。
  **待查**：DTS 里 `&pcie_rc` 的 `reset-gpios`（PD22）和 `power-gpios`（写的是 PL3）都注释掉了，
  而原理图上 PERST 在 PD22、`PCIE_PWREN_H` 看起来在 PD23。FPC 上接设备时电源使能/复位可能没人驱动，
  需要有 PCIe 转接板时实测。
