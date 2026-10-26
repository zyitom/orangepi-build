#!/bin/bash
# deep-suspend-loop.sh -- ON THE HOST. Repeated deep suspend/resume on the board.
#
#   BOARD=172.16.0.193 [N=50] [SLEEP_S=15] bash e902/tests/board/deep-suspend-loop.sh
#
# Runs N cycles detached on the board (nohup, log in /home/orangepi/deep-loop.log, on disk so it survives a hang):
# RTC alarm +SLEEP_S, deep suspend, then per cycle one line with
#   rc       echo mem > /sys/power/state return code
#   slept    wall-clock seconds the suspend took (alarm + resume)
#   devres   "PM: resume of devices complete after X msecs"
#   wifi     wlan0 operstate and a ping to the default gateway, and how
#            many seconds after resume the gateway answered
#   warn     new WARNING/BUG/Oops lines in dmesg during that cycle
# LOGLEVEL=7 puts the whole kernel log on the A55 console (default 4: errors).
# Uses whatever SCP is on the card (flash it first, e.g. with
# deep-suspend-retest.sh). The A55 console is captured with host timestamps.
# A cycle that does not finish within STALL_S seconds counts as a hang: the
# release SCP has no console rescue, so the board then needs a power cycle.
set -u

E=$(cd "$(dirname "$0")/../.." && pwd)
R=$(dirname "$E")
BOARD=${BOARD:?set BOARD=<ip>}
N=${N:-50}
SLEEP_S=${SLEEP_S:-15}
STALL_S=${STALL_S:-120}
LOGLEVEL=${LOGLEVEL:-4}		# console loglevel on the board during the loop
S="$R/ar0234-port/tools/ssh_board.sh"
export BOARD
BOARD_PASS=${BOARD_PASS-orangepi}
B() { timeout 60 "$S" "$@"; }
BSUDO() { B "printf '%s\n' '$BOARD_PASS' | sudo -S -p '' $*"; }

OUT=$E/verify-logs/deep-loop-$(date +%Y%m%d-%H%M%S)
mkdir -p "$OUT"
ARM_LINK=$(ls /dev/serial/by-id/usb-1a86_*-if00-port0 2>/dev/null | head -1)
CAP=""
cleanup() { [ -n "$CAP" ] && kill $CAP 2>/dev/null; wait 2>/dev/null; }
trap cleanup EXIT
if [ -n "$ARM_LINK" ]; then
	pkill -f "serial-cap.py $ARM_LINK " 2>/dev/null
	python3 "$E/tools/serial-cap.py" "$ARM_LINK" 115200 "$OUT/arm.log" &
	CAP=$!
fi

B true || { echo "board $BOARD not reachable"; exit 1; }
echo "board: $(B 'uname -r; uptime')"
echo "SCP on the card: see the last flash-* log; logs in $OUT"

cat > "$OUT/loop.sh" <<EOF
N=$N
SLEEP_S=$SLEEP_S
LOGLEVEL=$LOGLEVEL
EOF
cat >> "$OUT/loop.sh" <<'EOF'
sleep 3		# let the launching ssh session close first
echo $LOGLEVEL > /proc/sys/kernel/printk
echo N > /sys/module/printk/parameters/console_suspend
echo 1 > /sys/power/pm_print_times
gw=$(ip route | awk '/^default/{print $3; exit}')
echo "loop start: N=$N sleep=$SLEEP_S gw=$gw $(date)"
dmesg -c > /dev/null
i=1
while [ $i -le $N ]; do
	echo 0 > /sys/class/rtc/rtc0/wakealarm
	echo +$SLEEP_S > /sys/class/rtc/rtc0/wakealarm
	echo deep > /sys/power/mem_sleep
	sync
	t0=$(date +%s)
	echo mem > /sys/power/state
	rc=$?
	t1=$(date +%s)
	echo 0 > /sys/class/rtc/rtc0/wakealarm
	msg=$(dmesg -c)
	echo "$msg" > /home/orangepi/deep-loop-cycle-$((i % 3)).dmesg	# last 3 cycles, for post-mortem
	devres=$(echo "$msg" | sed -n 's/.*PM: resume of devices complete after \([0-9.]*\) msecs.*/\1/p' | tail -1)
	warn=$(echo "$msg" | grep -cE 'WARNING:|BUG:|Oops|Internal error')
	wifi=fail; tw=-
	k=0
	while [ $k -lt 30 ]; do
		if [ -n "$gw" ] && ping -c1 -W1 "$gw" > /dev/null 2>&1; then wifi=ok; tw=$k; break; fi
		k=$((k + 1)); sleep 1
	done
	op=$(cat /sys/class/net/wlan0/operstate 2>/dev/null)
	echo "cycle $i rc=$rc slept=$((t1 - t0))s devres=${devres:-?}ms wlan0=$op gw=$wifi after=${tw}s warn=$warn"
	[ "$warn" != 0 ] && echo "$msg" | grep -E -A3 'WARNING:|BUG:|Oops|Internal error' | head -20 | sed 's/^/    /'
	sync
	i=$((i + 1))
	sleep 5
done
echo s2idle > /sys/power/mem_sleep
echo "loop done $(date)"
sync
EOF
Q=$(base64 -w0 < "$OUT/loop.sh")
B "echo $Q | base64 -d > /tmp/deep-loop.sh"
BSUDO "sh -c 'nohup sh /tmp/deep-loop.sh < /dev/null > /home/orangepi/deep-loop.log 2>&1 &'"
echo "started $(date +%T): $N cycles of ${SLEEP_S}s"

last=-1; t_last=$(date +%s)
while :; do
	sleep 20
	L=$(B "cat /home/orangepi/deep-loop.log" 2>/dev/null) || L=""
	[ -n "$L" ] && echo "$L" > "$OUT/board.log"
	n=$(echo "$L" | grep -c '^cycle ')
	# an unreachable board must not reset the stall timer
	if [ -n "$L" ] && [ "$n" != "$last" ]; then
		[ "$n" -gt 0 ] && echo "$L" | grep '^cycle ' | tail -n +$((last > 0 ? last + 1 : 1))
		last=$n; t_last=$(date +%s)
	fi
	echo "$L" | grep -q '^loop done' && break
	# ssh only gets through in the ~10 s the board is awake per cycle and can
	# miss it for minutes (10-10 run: "STALL" at cycle 29 while the board went
	# on to cycle 50). A55 console output is the liveness signal: a hung
	# resume goes silent there.
	if [ -n "$CAP" ] && [ -f "$OUT/arm.log" ] &&
	   [ $(( $(date +%s) - $(stat -c %Y "$OUT/arm.log") )) -lt $((STALL_S + SLEEP_S)) ]; then
		t_last=$(( t_last > $(date +%s) - STALL_S ? t_last : $(date +%s) - STALL_S ))
	fi
	if [ $(( $(date +%s) - t_last )) -gt $((STALL_S + SLEEP_S)) ]; then
		echo "STALL: no new cycle for $(( $(date +%s) - t_last ))s after cycle $last (A55 console: $OUT/arm.log)"
		break
	fi
done

echo "=== summary ==="
L=$(cat "$OUT/board.log" 2>/dev/null)
tot=$(echo "$L" | grep -c '^cycle ')
okrc=$(echo "$L" | grep -c '^cycle .* rc=0 ')
okwifi=$(echo "$L" | grep -c ' gw=ok ')
nwarn=$(echo "$L" | grep '^cycle ' | grep -vc ' warn=0$')
echo "cycles $tot/$N, rc=0 $okrc, wifi back $okwifi, cycles with warnings $nwarn"
echo "$L" | grep '^cycle ' | sed -n 's/.*devres=\([0-9.]*\)ms.*/\1/p' | sort -n | awk '{a[NR]=$1} END{if(NR) printf "device resume ms: min %s median %s max %s\n", a[1], a[int((NR+1)/2)], a[NR]}'
echo "$L" | grep '^cycle ' | sed -n 's/.*after=\([0-9]*\)s.*/\1/p' | sort -n | awk '{a[NR]=$1} END{if(NR) printf "wifi back after s: min %s median %s max %s\n", a[1], a[int((NR+1)/2)], a[NR]}'
echo "logs in $OUT"
[ "$tot" = "$N" ] && [ "$okrc" = "$N" ]
