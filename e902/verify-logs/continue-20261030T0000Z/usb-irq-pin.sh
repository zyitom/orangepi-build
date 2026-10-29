#!/bin/sh
# zero3w-usb-irq-pin: keep dwc3 gadget IRQ (78) and its RT threads on CPU6.
# Why: irq/78-s-dwc3 (SCHED_FIFO 50) burns ~79% of one CPU under full NCM load;
# on CPU0 that exhausts the 950ms/1000ms RT budget -> system-wide RT throttling.
# Steering to CPU6 keeps CPU0 clean; CPU6 stays under budget (858ms < 950ms).
# Rollback: systemctl disable --now zero3w-usb-irq-pin; echo ff > /proc/irq/78/smp_affinity
IRQ=78
MASK=40
CORE=6
while :; do
  if [ -d /proc/irq/$IRQ ]; then
    cur=$(cat /proc/irq/$IRQ/smp_affinity 2>/dev/null)
    [ "$cur" != "$MASK" ] && echo $MASK > /proc/irq/$IRQ/smp_affinity 2>/dev/null
    for t in /proc/[0-9]*/task/[0-9]*; do
      c=$(cat $t/comm 2>/dev/null)
      case "$c" in
        irq/$IRQ-dwc3*|irq/$IRQ-s-dwc3*)
          a=$(taskset -pc $(basename $t) 2>/dev/null | awk -F: '{print $2}' | tr -d ' ')
          [ "$a" != "$CORE" ] && taskset -pc $CORE $(basename $t) >/dev/null 2>&1
          ;;
      esac
    done
  fi
  sleep 10
done
