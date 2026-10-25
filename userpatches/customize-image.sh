#!/bin/bash

# arguments: $RELEASE $LINUXFAMILY $BOARD $BUILD_DESKTOP
#
# This is the image customization script

# NOTE: It is copied to /tmp directory inside the image
# and executed there inside chroot environment
# so don't reference any files that are not already installed

# NOTE: If you want to transfer files between chroot and host
# userpatches/overlay directory on host is bind-mounted to /tmp/overlay in chroot
# The sd card's root path is accessible via $SDCARD variable.

RELEASE=$1
LINUXFAMILY=$2
BOARD=$3
BUILD_DESKTOP=$4

# Zero3W noble locale 损坏检测与修复（仅 noble+orangepizero3w 调用，Z6/Z7/Z9）。
# 历史根因：老 preset 未设 DEST_LANG，debootstrap.sh 的
# sed "s/^# $DEST_LANG/$DEST_LANG/" 退化成 "s/^# //"，把 /etc/locale.gen 的
# 头注释散文行去掉注释：散文被当 locale 定义、全部 locale 被启用，locales
# postinst 半配置；且随后的 update-locale LANG= 写入空默认值。
# 检测以实际损坏特征为准（locale.gen 存在未注释的非 "locale charset" 行、
# 或 LANG 为空/含空白），不以头注释存在与否判断——合法的无头注释/非英语
# 最小配置不得误改。修复任一步失败必须非零退出，防止把坏状态打进镜像。
# Z3W_*_FILE / Z3W_CMD_* 只是离线 fixture 测试的注入点，缺省即真实路径与命令。
_z3w_heal_locale() {
	local lg="${Z3W_LOCALE_GEN_FILE:-/etc/locale.gen}"
	local dl="${Z3W_DEFAULT_LOCALE_FILE:-/etc/default/locale}"
	local reason="" lang
	[[ -f "$lg" ]] || return 0
	if grep -vE '^[[:space:]]*(#|$)' "$lg" 2>/dev/null \
		| grep -qvE '^[A-Za-z0-9_.@+-]+[[:space:]]+[A-Za-z0-9_.+-]+[[:space:]]*$'; then
		reason="locale.gen 含未注释的非 <locale> <charset> 行"
	fi
	lang="$(sed -n 's/^LANG="\{0,1\}\([^"]*\)"\{0,1\}$/\1/p' "$dl" 2>/dev/null | tail -1)"
	if [[ -z "$lang" || "$lang" != "${lang// /}" ]]; then
		reason="${reason:+$reason; }LANG 为空/含空白"
	fi
	[[ -n "$reason" ]] || return 0
	echo "customize-image: healing damaged locale config: $reason"
	printf 'C.UTF-8 UTF-8\nen_US.UTF-8 UTF-8\nzh_CN.UTF-8 UTF-8\n' > "$lg" || return 1
	sed -i '/^\(LANGUAGE\|LC_[A-Z_]\{1,\}\)=$/d' "$dl" 2>/dev/null
	sed -i '/^\(LANGUAGE\|LC_[A-Z_]\{1,\}\)=$/d' /etc/locale.conf 2>/dev/null
	if ! "${Z3W_CMD_DPKG:-dpkg}" --configure -a; then
		echo "customize-image: dpkg --configure -a 失败" >&2
		return 1
	fi
	if ! "${Z3W_CMD_LOCALE_GEN:-locale-gen}"; then
		echo "customize-image: locale-gen 失败" >&2
		return 1
	fi
	# Ubuntu 24.04 的 update-locale 默认写 /etc/locale.conf，而 PAM
	# （gdm-password/login: pam_env envfile=）读 /etc/default/locale；两份
	# 在坏缓存里都是空 LANG，用官方工具分别显式写，缺一份不可接受。
	if ! "${Z3W_CMD_UPDATE_LOCALE:-update-locale}" --locale-file=/etc/default/locale LANG=en_US.UTF-8; then
		echo "customize-image: update-locale /etc/default/locale 失败" >&2
		return 1
	fi
	if ! "${Z3W_CMD_UPDATE_LOCALE:-update-locale}" --locale-file=/etc/locale.conf LANG=en_US.UTF-8; then
		echo "customize-image: update-locale /etc/locale.conf 失败" >&2
		return 1
	fi
	return 0
}

Main() {
	case $RELEASE in
		xenial)
			# your code here
			;;
		stretch)
			# your code here
			# InstallOpenMediaVault # uncomment to get an OMV 4 image
			;;
		buster)
			# your code here
			;;
		bullseye)
			# your code here
			;;
		bionic)
			# your code here
			;;
		focal)
			# your code here
			;;
		bookworm|jammy|noble)
			# noble Zero3W 恢复兜底：空 DEST_LANG 造成的 locale 损坏在此
			# 检测并修复；检测基于实际损坏特征，健康的 bookworm/jammy 或
			# 任何健康 locale 配置不会进入修复路径，修复失败则中止构建。
			if [[ "$RELEASE" == noble && "$BOARD" == orangepizero3w ]]; then
				_z3w_heal_locale || exit 1
			fi
			# 最小镜像默认不带 WiFi supplicant：NetworkManager 会报
			# "Failed to D-Bus activate wpa_supplicant service"，把 wlan0
			# 标成 unavailable、扫描被拒。补上，否则镜像没有 WiFi。
			apt-get -y -qq install wpasupplicant >/dev/null 2>&1 || \
				echo "customize-image: wpasupplicant install failed"
			# RT / 相机测试工具：cyclictest、trace-cmd、压力负载，以及板上编
			# ar0234 userspace 用的 g++/make。rtla 不在循环里：Ubuntu/Debian
			# 的发行版都没有 rtla 包，装了必然失败；二进制走下面的 overlay 拷贝。
			# 逐个装，某个包缺了不影响其它的。
			for p in rt-tests trace-cmd stress-ng v4l-utils build-essential gpiod; do
				apt-get -y -qq install $p >/dev/null 2>&1 || \
					echo "customize-image: $p install failed"
			done
			# rtla（timerlat/osnoise）：userpatches/overlay/rtla/rtla 是从
			# kernel 6.6 的 tools/tracing/rtla 交叉编的，不依赖内核版本，
			# 只要 tracefs 和 libtraceevent/libtracefs（trace-cmd 会带上）。
			if [ -f /tmp/overlay/rtla/rtla ]; then
				install -m 755 /tmp/overlay/rtla/rtla /usr/local/bin/rtla && \
					echo "customize-image: rtla installed from overlay"
			fi
			# Ubuntu noble 移除了 pam_lastlog.so，但 /etc/pam.d/login 还在引用，
			# 每次控制台登录报 "PAM unable to dlopen"。
			sed -i '/pam_lastlog/d' /etc/pam.d/login 2>/dev/null || true
			if [ "$BOARD" = orangepizero3w ]; then Zero3wTweaks; fi
			;;
	esac
} # Main

# Zero 3W 板级修正（文件与 Buildroot 镜像共用：userpatches/overlay/zero3w/README.md）
Zero3wTweaks() {
	local Z=/tmp/overlay/zero3w
	# WiFi：AIC8800 开省电时漏回 AP 的保活探测，每 5-10 分钟被以 reason=4 断开
	install -D -m 644 $Z/70-wifi-powersave-off.rules /etc/udev/rules.d/70-wifi-powersave-off.rules
	mkdir -p /etc/NetworkManager/conf.d
	printf '[connection]\nwifi.powersave = 2\n' > /etc/NetworkManager/conf.d/zero3w-wifi-powersave-off.conf
	# 实时核（cpu5）所在的 A55 簇固定频率：schedutil 下每秒调压 ~100 次（I2C 写 PMIC）
	# 休眠默认 s2idle：deep 进固件后醒不来（RTC 闹钟/WoWLAN 都试过）
	install -D -m 644 $Z/zero3w-sleep.conf /etc/tmpfiles.d/zero3w-sleep.conf
	install -m 644 $Z/zero3w-rt-cpufreq.service /etc/systemd/system/
	systemctl enable zero3w-rt-cpufreq.service >/dev/null 2>&1
	# 蓝牙：厂家 hciattach 的 aic 初始化总写 10:11:12:13:14:15，改成每颗芯片自己的地址
	if gcc -O2 -Wall -o /usr/local/bin/aic-btaddr $Z/aic-btaddr.c; then
		install -m 644 $Z/zero3w-btaddr.service /etc/systemd/system/
		systemctl enable zero3w-btaddr.service >/dev/null 2>&1
	else
		echo "customize-image: aic-btaddr build failed"
	fi
}

InstallOpenMediaVault() {
	# use this routine to create a Debian based fully functional OpenMediaVault
	# image (OMV 3 on Jessie, OMV 4 with Stretch). Use of mainline kernel highly
	# recommended!
	#
	# Please note that this variant changes Orange Pi default security 
	# policies since you end up with root password 'openmediavault' which
	# you have to change yourself later. SSH login as root has to be enabled
	# through OMV web UI first
	#
	# This routine is based on idea/code courtesy Benny Stark. For fixes,
	# discussion and feature requests please refer to
	# https://forum.armbian.com/index.php?/topic/2644-openmediavault-3x-customize-imagesh/

	echo root:openmediavault | chpasswd
	rm /root/.not_logged_in_yet
	. /etc/default/cpufrequtils
	export LANG=C LC_ALL="en_US.UTF-8"
	export DEBIAN_FRONTEND=noninteractive
	export APT_LISTCHANGES_FRONTEND=none

	case ${RELEASE} in
		jessie)
			OMV_Name="erasmus"
			OMV_EXTRAS_URL="https://github.com/OpenMediaVault-Plugin-Developers/packages/raw/master/openmediavault-omvextrasorg_latest_all3.deb"
			;;
		stretch)
			OMV_Name="arrakis"
			OMV_EXTRAS_URL="https://github.com/OpenMediaVault-Plugin-Developers/packages/raw/master/openmediavault-omvextrasorg_latest_all4.deb"
			;;
	esac

	# Add OMV source.list and Update System
	cat > /etc/apt/sources.list.d/openmediavault.list <<- EOF
	deb https://openmediavault.github.io/packages/ ${OMV_Name} main
	## Uncomment the following line to add software from the proposed repository.
	deb https://openmediavault.github.io/packages/ ${OMV_Name}-proposed main
	
	## This software is not part of OpenMediaVault, but is offered by third-party
	## developers as a service to OpenMediaVault users.
	# deb https://openmediavault.github.io/packages/ ${OMV_Name} partner
	EOF

	# Add OMV and OMV Plugin developer keys, add Cloudshell 2 repo for XU4
	if [ "${BOARD}" = "odroidxu4" ]; then
		add-apt-repository -y ppa:kyle1117/ppa
		sed -i 's/jessie/xenial/' /etc/apt/sources.list.d/kyle1117-ppa-jessie.list
	fi
	mount --bind /dev/null /proc/mdstat
	apt-get update
	apt-get --yes --force-yes --allow-unauthenticated install openmediavault-keyring
	apt-key adv --keyserver hkp://keyserver.ubuntu.com:80 --recv-keys 7AA630A1EDEE7D73
	apt-get update

	# install debconf-utils, postfix and OMV
	HOSTNAME="${BOARD}"
	debconf-set-selections <<< "postfix postfix/mailname string ${HOSTNAME}"
	debconf-set-selections <<< "postfix postfix/main_mailer_type string 'No configuration'"
	apt-get --yes --force-yes --allow-unauthenticated  --fix-missing --no-install-recommends \
		-o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" install \
		debconf-utils postfix
	# move newaliases temporarely out of the way (see Ubuntu bug 1531299)
	cp -p /usr/bin/newaliases /usr/bin/newaliases.bak && ln -sf /bin/true /usr/bin/newaliases
	sed -i -e "s/^::1         localhost.*/::1         ${HOSTNAME} localhost ip6-localhost ip6-loopback/" \
		-e "s/^127.0.0.1   localhost.*/127.0.0.1   ${HOSTNAME} localhost/" /etc/hosts
	sed -i -e "s/^mydestination =.*/mydestination = ${HOSTNAME}, localhost.localdomain, localhost/" \
		-e "s/^myhostname =.*/myhostname = ${HOSTNAME}/" /etc/postfix/main.cf
	apt-get --yes --force-yes --allow-unauthenticated  --fix-missing --no-install-recommends \
		-o Dpkg::Options::="--force-confdef" -o Dpkg::Options::="--force-confold" install \
		openmediavault

	# install OMV extras, enable folder2ram and tweak some settings
	FILE=$(mktemp)
	wget "$OMV_EXTRAS_URL" -qO $FILE && dpkg -i $FILE
	
	/usr/sbin/omv-update
	# Install flashmemory plugin and netatalk by default, use nice logo for the latter,
	# tweak some OMV settings
	. /usr/share/openmediavault/scripts/helper-functions
	apt-get -y -q install openmediavault-netatalk openmediavault-flashmemory
	AFP_Options="mimic model = Macmini"
	SMB_Options="min receivefile size = 16384\nwrite cache size = 524288\ngetwd cache = yes\nsocket options = TCP_NODELAY IPTOS_LOWDELAY"
	xmlstarlet ed -L -u "/config/services/afp/extraoptions" -v "$(echo -e "${AFP_Options}")" /etc/openmediavault/config.xml
	xmlstarlet ed -L -u "/config/services/smb/extraoptions" -v "$(echo -e "${SMB_Options}")" /etc/openmediavault/config.xml
	xmlstarlet ed -L -u "/config/services/flashmemory/enable" -v "1" /etc/openmediavault/config.xml
	xmlstarlet ed -L -u "/config/services/ssh/enable" -v "1" /etc/openmediavault/config.xml
	xmlstarlet ed -L -u "/config/services/ssh/permitrootlogin" -v "0" /etc/openmediavault/config.xml
	xmlstarlet ed -L -u "/config/system/time/ntp/enable" -v "1" /etc/openmediavault/config.xml
	xmlstarlet ed -L -u "/config/system/time/timezone" -v "UTC" /etc/openmediavault/config.xml
	xmlstarlet ed -L -u "/config/system/network/dns/hostname" -v "${HOSTNAME}" /etc/openmediavault/config.xml
	xmlstarlet ed -L -u "/config/system/monitoring/perfstats/enable" -v "0" /etc/openmediavault/config.xml
	echo -e "OMV_CPUFREQUTILS_GOVERNOR=${GOVERNOR}" >>/etc/default/openmediavault
	echo -e "OMV_CPUFREQUTILS_MINSPEED=${MIN_SPEED}" >>/etc/default/openmediavault
	echo -e "OMV_CPUFREQUTILS_MAXSPEED=${MAX_SPEED}" >>/etc/default/openmediavault
	for i in netatalk samba flashmemory ssh ntp timezone interfaces cpufrequtils monit collectd rrdcached ; do
		/usr/sbin/omv-mkconf $i
	done
	/sbin/folder2ram -enablesystemd || true
	sed -i 's|-j /var/lib/rrdcached/journal/ ||' /etc/init.d/rrdcached

	# Fix multiple sources entry on ARM with OMV4
	sed -i '/stretch-backports/d' /etc/apt/sources.list

	# rootfs resize to 7.3G max and adding omv-initsystem to firstrun -- q&d but shouldn't matter
	echo 15500000s >/root/.rootfs_resize
	sed -i '/systemctl\ disable\ orangepi-firstrun/i \
	mv /usr/bin/newaliases.bak /usr/bin/newaliases \
	export DEBIAN_FRONTEND=noninteractive \
	sleep 3 \
	apt-get install -f -qq python-pip python-setuptools || exit 0 \
	pip install -U tzupdate \
	tzupdate \
	read TZ </etc/timezone \
	/usr/sbin/omv-initsystem \
	xmlstarlet ed -L -u "/config/system/time/timezone" -v "${TZ}" /etc/openmediavault/config.xml \
	/usr/sbin/omv-mkconf timezone \
	lsusb | egrep -q "0b95:1790|0b95:178a|0df6:0072" || sed -i "/ax88179_178a/d" /etc/modules' /usr/lib/orangepi/orangepi-firstrun
	sed -i '/systemctl\ disable\ orangepi-firstrun/a \
	sleep 30 && sync && reboot' /usr/lib/orangepi/orangepi-firstrun

	# add USB3 Gigabit Ethernet support
	echo -e "r8152\nax88179_178a" >>/etc/modules

	case ${BOARD} in
		odroidxu4)
			HMP_Fix='; taskset -c -p 4-7 $i '
			# Cloudshell stuff (fan, lcd, missing serials on 1st CS2 batch)
			echo "H4sIAKdXHVkCA7WQXWuDMBiFr+eveOe6FcbSrEIH3WihWx0rtVbUFQqCqAkYGhJn
			tF1x/vep+7oebDfh5DmHwJOzUxwzgeNIpRp9zWRegDPznya4VDlWTXXbpS58XJtD
			i7ICmFBFxDmgI6AXSLgsiUop54gnBC40rkoVA9rDG0SHHaBHPQx16GN3Zs/XqxBD
			leVMFNAz6n6zSWlEAIlhEw8p4xTyFtwBkdoJTVIJ+sz3Xa9iZEMFkXk9mQT6cGSQ
			QL+Cr8rJJSmTouuuRzfDtluarm1aLVHksgWmvanm5sbfOmY3JEztWu5tV9bCXn4S
			HB8RIzjoUbGvFvPw/tmr0UMr6bWSBupVrulY2xp9T1bruWnVga7DdAqYFgkuCd3j
			vORUDQgej9HPJxmDDv+3WxblBSuYFH8oiNpHz8XvPIkU9B3JVCJ/awIAAA==" \
			| tr -d '[:blank:]' | base64 --decode | gunzip -c >/usr/local/sbin/cloudshell2-support.sh
			chmod 755 /usr/local/sbin/cloudshell2-support.sh
			apt install -y i2c-tools odroid-cloudshell cloudshell2-fan
			sed -i '/systemctl\ disable\ orangepi-firstrun/i \
			lsusb | grep -q -i "05e3:0735" && sed -i "/exit\ 0/i echo 20 > /sys/class/block/sda/queue/max_sectors_kb" /etc/rc.local \
			/usr/sbin/i2cdetect -y 1 | grep -q "60: 60" && /usr/local/sbin/cloudshell2-support.sh' /usr/lib/orangepi/orangepi-firstrun
			;;
		bananapim3|nanopifire3|nanopct3plus|nanopim3)
			HMP_Fix='; taskset -c -p 4-7 $i '
			;;
		edge*|ficus|firefly-rk3399|nanopct4|nanopim4|nanopineo4|renegade-elite|roc-rk3399-pc|rockpro64)
			HMP_Fix='; taskset -c -p 4-5 $i '
			;;
	esac
	echo "* * * * * root for i in \`pgrep \"ftpd|nfsiod|smbd|afpd|cnid\"\` ; do ionice -c1 -p \$i ${HMP_Fix}; done >/dev/null 2>&1" \
		>/etc/cron.d/make_nas_processes_faster
	chmod 600 /etc/cron.d/make_nas_processes_faster

	# add SATA port multiplier hint if appropriate
	[ "${LINUXFAMILY}" = "sunxi" ] && \
		echo -e "#\n# If you want to use a SATA PM add \"ahci_sunxi.enable_pmp=1\" to bootargs above" \
		>>/boot/boot.cmd

	# Filter out some log messages
	echo ':msg, contains, "do ionice -c1" ~' >/etc/rsyslog.d/omv-orangepi.conf
	echo ':msg, contains, "action " ~' >>/etc/rsyslog.d/omv-orangepi.conf
	echo ':msg, contains, "netsnmp_assert" ~' >>/etc/rsyslog.d/omv-orangepi.conf
	echo ':msg, contains, "Failed to initiate sched scan" ~' >>/etc/rsyslog.d/omv-orangepi.conf

	# Fix little python bug upstream Debian 9 obviously ignores
	if [ -f /usr/lib/python3.5/weakref.py ]; then
		wget -O /usr/lib/python3.5/weakref.py \
		https://raw.githubusercontent.com/python/cpython/9cd7e17640a49635d1c1f8c2989578a8fc2c1de6/Lib/weakref.py
	fi

	# clean up and force password change on first boot
	umount /proc/mdstat
	chage -d 0 root
} # InstallOpenMediaVault

UnattendedStorageBenchmark() {
	# Function to create Orange Pi images ready for unattended storage performance testing.
	# Useful to use the same OS image with a bunch of different SD cards or eMMC modules
	# to test for performance differences without wasting too much time.

	rm /root/.not_logged_in_yet

	apt-get -qq install time

	wget -qO /usr/local/bin/sd-card-bench.sh https://raw.githubusercontent.com/ThomasKaiser/sbc-bench/master/sd-card-bench.sh
	chmod 755 /usr/local/bin/sd-card-bench.sh

	sed -i '/^exit\ 0$/i \
	/usr/local/bin/sd-card-bench.sh &' /etc/rc.local
} # UnattendedStorageBenchmark

InstallAdvancedDesktop()
{
	apt-get install -yy transmission libreoffice libreoffice-style-tango meld remmina thunderbird kazam avahi-daemon
	[[ -f /usr/share/doc/avahi-daemon/examples/sftp-ssh.service ]] && cp /usr/share/doc/avahi-daemon/examples/sftp-ssh.service /etc/avahi/services/
	[[ -f /usr/share/doc/avahi-daemon/examples/ssh.service ]] && cp /usr/share/doc/avahi-daemon/examples/ssh.service /etc/avahi/services/
	apt clean
} # InstallAdvancedDesktop

Main "$@"
