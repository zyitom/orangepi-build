#!/bin/sh
# zero3w-usb-irq-pin: keep the dwc3 gadget IRQ (78) and its two PREEMPT_RT
# handler threads on CPU6.
#
# Why: unpin, the GIC/wakeupgen routes IRQ78 to a single core and the RT
# threads follow it, serializing the whole dwc3 gadget + NCM/TCP pipeline on
# one core. On a little A55 that costs ~1.33 ms of thread time per interrupt
# (~3x throughput loss, RT budget can be exhausted); on CPU6 (A76) the same
# load runs at ~0.29 ms/interrupt with RT headroom. Measured 2026-10-29 on
# acl6 (see e902/doc/e902/CONTINUE-20261030-PM-DWC3-RT-CLOSE.md).
# This is a measured mitigation, NOT a dwc3 driver fix.
#
# Rollback: systemctl disable --now zero3w-usb-irq-pin;
#   echo ff > /proc/irq/78/smp_affinity; taskset -pc 0-7 <both thread tids>
#
# Guards: only act while IRQ78 still is the dwc3 gadget IRQ and CPU6 exists
# and is online; otherwise wait (no side effects). No global RT tuning.

IRQ=78
MASK=40
CORE=6
CPUDIR=/sys/devices/system/cpu/cpu$CORE

cpu_ok() {
	[ -d "$CPUDIR" ] || return 1
	if [ -r "$CPUDIR/online" ]; then
		onl=
		read -r onl < "$CPUDIR/online" || onl=
		[ "$onl" = "1" ] || return 1
	fi
	return 0
}

# /proc/interrupts line looks like " 78: ... Level dwc3"; require both the
# exact IRQ number field and the dwc3 action name before touching anything.
irq_is_dwc3() {
	[ -r /proc/interrupts ] || return 1
	while read -r nr rest; do
		[ "$nr" = "$IRQ:" ] || continue
		case " $rest" in
			*" dwc3") return 0 ;;
		esac
	done < /proc/interrupts
	return 1
}

while :; do
	if cpu_ok && irq_is_dwc3; then
		cur=
		read -r cur < /proc/irq/$IRQ/smp_affinity 2>/dev/null || cur=
		if [ "$cur" != "$MASK" ]; then
			echo $MASK > /proc/irq/$IRQ/smp_affinity 2>/dev/null
		fi
		# exact match of the two forced-threaded handler threads only
		for t in /proc/[0-9]*/task/[0-9]*; do
			c=
			read -r c < "$t/comm" 2>/dev/null || continue
			case "$c" in
				irq/$IRQ-dwc3|irq/$IRQ-s-dwc3)
					taskset -pc $CORE "${t##*/}" >/dev/null 2>&1
					;;
			esac
		done
	fi
	sleep 10
done
