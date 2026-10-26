#!/bin/sh
# ncm-gadget.sh -- ON THE BOARD (root). USB NCM network gadget on a chosen UDC.
#
#   sh ncm-gadget.sh [udc]      # default 6a00000.xhci2-controller (USB3 Type-C, dwc3)
#   sh ncm-gadget.sh stop
#
# The USB3 Type-C port is dual-role: dwc3 (dr_mode otg) + fusb302 TCPM, which
# puts it in device mode when the partner is a host (see
# /sys/class/typec/port0/data_role). The PC sees a cdc_ncm network interface
# with MAC 02:a7:33:00:00:01; the board side is usbN with 02:a7:33:00:00:02.
# No DHCP server on the image: use IPv6 link-local (ping -6 ff02::1%<pc-if>).
# For the USB2 OTG port (4100000.udc-controller) see bulk-gadget.sh.
set -e
G=/sys/kernel/config/usb_gadget/ncm
UDC=${1:-6a00000.xhci2-controller}

if [ "$UDC" = stop ]; then
	[ -d $G ] || exit 0
	echo "" > $G/UDC 2>/dev/null || true
	rm -f $G/configs/c.1/ncm.usb0
	rmdir $G/configs/c.1/strings/0x409 $G/configs/c.1 $G/functions/ncm.usb0 $G/strings/0x409 $G
	echo stopped
	exit 0
fi

mountpoint -q /sys/kernel/config || mount -t configfs none /sys/kernel/config
mkdir -p $G
cd $G
echo 0x1f3a > idVendor		# Allwinner
echo 0xa734 > idProduct		# != 0xa733 of bulk-gadget.sh
mkdir -p strings/0x409
echo "Allwinner" > strings/0x409/manufacturer
echo "A733 NCM ($UDC)" > strings/0x409/product
mkdir -p functions/ncm.usb0
echo 02:a7:33:00:00:01 > functions/ncm.usb0/host_addr
echo 02:a7:33:00:00:02 > functions/ncm.usb0/dev_addr
mkdir -p configs/c.1/strings/0x409
echo "NCM" > configs/c.1/strings/0x409/configuration
echo 500 > configs/c.1/MaxPower
[ -e configs/c.1/ncm.usb0 ] || ln -s functions/ncm.usb0 configs/c.1/
echo "$UDC" > UDC
IF=$(cat functions/ncm.usb0/ifname)
ip link set "$IF" up
echo "bound to $UDC, board interface $IF; UDC state: $(cat /sys/class/udc/$UDC/state), speed: $(cat /sys/class/udc/$UDC/current_speed)"
