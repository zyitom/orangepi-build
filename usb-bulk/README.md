# usb-bulk —— A733 作为 USB Device 的 BULK 数据通道

板子通过 **FunctionFS**(内核现成,`CONFIG_USB_F_FS=y`)变成一个带
两个 BULK 端点(OUT 0x01 / IN 0x81,高速 512B)的自定义 USB 设备;
PC 端用 **libusb/pyusb** 对端点做 bulk 收发。全程不需要写内核驱动。

```
usb-bulk/
├── ffs-bulk.c       板端守护进程(描述符 + ep0 处理 + echo/stream 数据环)
├── ffs-bulk         交叉编译好的 aarch64 二进制
├── bulk-gadget.sh   板端:otg 切 device → configfs 建 gadget → 绑 UDC → 起守护
├── ncm-gadget.sh    板端:NCM 网卡 gadget,默认绑 USB3 Type-C 口(dwc3)
├── tcp-sink.c       板端:TCP 吞吐测试端(镜像里没有 iperf3/nc,板上 gcc 现编)
└── host/bulk-test.py PC 端:pyusb 回环压测(echo 校验 + 吞吐)
```

## 板端(两条命令)

```bash
bash usb-bulk/bulk-gadget.sh          # 起 gadget + echo 模式守护
```

前提:OTG 口(USB2 Type-C)接到 PC。脚本会先把 usbc0 切到 device 角色
(`otg_role` 接口),没有 UDC 可绑时说明没进 device 模式/VBUS 没供电。

## PC 端

```bash
pip install pyusb                     # 需要 libusb-1.0
sudo python3 usb-bulk/host/bulk-test.py 8     # 回环 8 MB,打印吞吐
```

## 预期与注意

- OTG 口是 **USB2 高速**,理论 480 Mbit/s,实测回环 **~30-40 MB/s** 上下。
- **USB3 Type-C 口也能当 device**(2026-10-10 实测):dwc3 `dr_mode = "otg"` + fusb302 TCPM,
  对端是电脑时自动切到 device(`/sys/class/typec/port0/data_role` 显示 `[device]`),
  UDC 是 `6a00000.xhci2-controller`。`ncm-gadget.sh` 在这个口上起 NCM 网卡 gadget,
  电脑端枚举为 **10000M(USB 3.2 Gen 2)**,TCP 吞吐(`tcp-sink.c` + 电脑端 python socket,
  IPv6 链路本地地址,不需要 DHCP)**电脑→板 206 MB/s,板→电脑 271 MB/s**。
  bulk-gadget.sh 现在会自动选第一个 UDC(4100000,USB2 口);要走 USB3 口,
  把 `UDC=` 换成 `6a00000.xhci2-controller`。
- `ffs-bulk` 支持两种模式:`echo`(默认,回环校验)和 `stream`
  (`bash usb-bulk/bulk-gadget.sh stream`,板子单向推送,测上限)。
- 断开/重连:守护进程检测到 host 分离会退出;重插后重跑 bulk-gadget.sh。
- 改协议:echo 换成你自己的命令字/帧格式即可;PC 端仍用 libusb bulk 收发。
- 交叉编译命令(也可在板上用 gcc 13.3 直接编):
  `aarch64-linux-gnu-gcc -O2 -D_GNU_SOURCE -o ffs-bulk ffs-bulk.c`
