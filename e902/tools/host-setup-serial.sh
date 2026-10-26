#!/bin/bash
# host-setup-serial.sh -- one-time host setup for the two board consoles.
#
#   sudo bash e902/tools/host-setup-serial.sh
#
# - udev rule: both USB serial adapters readable/writable without sudo,
#   stable names /dev/ttyE902 (FTDI FT232H, S_UART0 PL2/PL3, 57600) and
#   /dev/ttyA55 (CH340, UART0, 115200) -- ttyUSB numbers swap across reboots;
# - ModemManager told to leave them alone (it probes new ttys and eats bytes);
# - brltty's CH340 rule disabled (Ubuntu's brltty grabs 1a86:7523 and the
#   ttyUSB disappears right after plugging);
# - the invoking user added to dialout.
set -eu

[ "$(id -u)" = 0 ] || { echo "run with sudo"; exit 1; }
U=${SUDO_USER:-}

cat > /etc/udev/rules.d/99-zero3w-serial.rules <<'EOF'
# Orange Pi Zero 3W consoles (e902/tools/host-setup-serial.sh)
SUBSYSTEM=="tty", ATTRS{idVendor}=="0403", ATTRS{idProduct}=="6014", MODE="0666", GROUP="dialout", SYMLINK+="ttyE902", ENV{ID_MM_DEVICE_IGNORE}="1"
SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", ATTRS{idProduct}=="7523", MODE="0666", GROUP="dialout", SYMLINK+="ttyA55", ENV{ID_MM_DEVICE_IGNORE}="1"
EOF
echo "wrote /etc/udev/rules.d/99-zero3w-serial.rules"

for f in /usr/lib/udev/rules.d/85-brltty.rules /lib/udev/rules.d/85-brltty.rules; do
	[ -f "$f" ] && grep -q '1a86.*7523' "$f" || continue
	ln -sf /dev/null /etc/udev/rules.d/85-brltty.rules
	echo "masked $f"
	break
done

udevadm control --reload-rules
udevadm trigger --subsystem-match=tty

[ -n "$U" ] && { usermod -aG dialout "$U"; echo "added $U to dialout (takes effect on next login; MODE 0666 covers now)"; }

sleep 1
ls -l /dev/ttyE902 /dev/ttyA55 2>&1 || true
ls -lL /dev/ttyE902 /dev/ttyA55 2>&1 || true
