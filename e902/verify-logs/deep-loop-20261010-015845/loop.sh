N=50
SLEEP_S=15
LOGLEVEL=7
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
