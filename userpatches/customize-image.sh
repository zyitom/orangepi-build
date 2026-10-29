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
			UbuntuDesktopBrand
			if [ "$BOARD" = orangepizero3w ]; then Zero3wTweaks; fi
			;;
	esac
} # Main

# Ubuntu 官方桌面品牌（审计见交接根 ubuntu-desktop-audit.md）。
# 窄门控：仅 noble + BUILD_DESKTOP=yes + 本交付两板（orangepizero3w/cubiea7z）
# 生效，其它发行版/板卡/CLI 镜像直接返回。品牌目标的关键命令必须真实失败
# 传播（exit 1），不允许成功退出但缺包。板级工具与硬件链（bsp-cli、
# orangepi-hardware-optimization、wiringpi）全部保留。
UbuntuDesktopBrand() {
	[ "$RELEASE" = "noble" ] || return 0
	[ "$BUILD_DESKTOP" = "yes" ] || return 0
	case "$BOARD" in orangepizero3w|cubiea7z) ;; *) return 0 ;; esac
	_ub_fail() { echo "customize-image: UbuntuDesktopBrand FAILED: $*"; exit 1; }

	# 官方 apt 元数据：失败必须中止
	apt-get update -qq || _ub_fail "apt-get update"

	# 官方桌面品牌包（noble 官方源）：ubuntu-session 46.0-1ubuntu4 /
	# ubuntu-settings 24.04.6 / Yaru 四件套 gtk/icon/gnome-shell/sound
	# 24.04.2-0ubuntu1 / plymouth-theme-spinner（官方开机画面）/
	# epiphany-browser 46.5-0ubuntu1（GNOME Web 官方 deb；chromium-browser
	# 是 snap 过渡 stub，不可用）。四包齐装保证 ubuntu session 真实默认生效。
	local pkgs="ubuntu-session ubuntu-settings yaru-theme-gtk yaru-theme-icon yaru-theme-gnome-shell yaru-theme-sound plymouth-theme-spinner epiphany-browser"
	DEBIAN_FRONTEND=noninteractive apt-get -y -qq install $pkgs || _ub_fail "apt-get install $pkgs"
	local p
	for p in $pkgs; do
		dpkg -s "$p" 2>/dev/null | grep -qx "Status: install ok installed" || _ub_fail "package not installed: $p"
	done

	# 官方壁纸文件恢复：厂商构建曾用 orangepi-default.png 覆盖
	# /usr/share/backgrounds/warty-final-ubuntu.png；按 dpkg 包 md5 表正常
	# 重装官方 ubuntu-wallpapers，并实际校验文件 md5（不篡改校验记录）。
	DEBIAN_FRONTEND=noninteractive apt-get -y -qq --reinstall install ubuntu-wallpapers || _ub_fail "reinstall ubuntu-wallpapers"
	local want got
	want=$(awk '$2=="usr/share/backgrounds/warty-final-ubuntu.png"{print $1}' /var/lib/dpkg/info/ubuntu-wallpapers*.md5sums 2>/dev/null)
	got=$(md5sum /usr/share/backgrounds/warty-final-ubuntu.png 2>/dev/null | awk '{print $1}')
	[ -n "$want" ] || _ub_fail "warty md5 not found in ubuntu-wallpapers md5sums"
	[ "$got" = "$want" ] || _ub_fail "warty-final-ubuntu.png md5 mismatch: got=$got want=$want"
	echo "customize-image: official wallpaper verified md5=$got"

	# 清除 chromium snap 过渡 stub（本 profile 浏览器为 epiphany-browser）
	if dpkg -s chromium-browser >/dev/null 2>&1; then
		DEBIAN_FRONTEND=noninteractive apt-get -y -qq purge chromium-browser || _ub_fail "purge chromium-browser"
	fi
	dpkg -s chromium-browser >/dev/null 2>&1 && _ub_fail "chromium-browser still installed after purge"

	# 官方 plymouth 主题：显式 --set 官方 spinner 主题（真实官方 alternative，
	# 非 auto 碰巧选择；bgrt 会显示固件厂商 logo，故选纯官方 spinner），
	# 随后同步 initrd 使活动主题生效。
	local theme=/usr/share/plymouth/themes/spinner/spinner.plymouth
	[ -f "$theme" ] || _ub_fail "official spinner theme missing"
	# plymouth-theme-spinner 的 postinst 只以 auto 模式注册 bgrt 候选
	# （link=/usr/share/plymouth/themes/default.plymouth，官方 postinst 实读），
	# spinner 不一定已在 linkgroup（000558 job 实测 --set 报 not registered）。
	# 先核真实 linkgroup，缺则用 --install 正常补注册官方 spinner 路径（绝对
	# link 路径 + 组名 + 官方 theme 路径；priority 100 低于官方 bgrt 的 110，
	# 不影响 auto 模式官方默认语义；仅 alternatives 配置，不改官方包 payload
	# 与校验元数据），再显式 --set。
	if ! update-alternatives --list default.plymouth 2>/dev/null | grep -qx "$theme"; then
		update-alternatives --install /usr/share/plymouth/themes/default.plymouth default.plymouth "$theme" 100 || _ub_fail "update-alternatives --install default.plymouth spinner"
	fi
	update-alternatives --set default.plymouth "$theme" || _ub_fail "update-alternatives --set default.plymouth"
	local alt
	alt=$(readlink -f /etc/alternatives/default.plymouth)
	[ "$alt" = "$(readlink -f "$theme")" ] || _ub_fail "default.plymouth alternative not spinner: $alt"
	echo "customize-image: plymouth default theme = $alt"
	update-initramfs -u || _ub_fail "update-initramfs -u"

	# 官方 banner / os-release：厂商构建会覆写 /etc/issue、/etc/issue.net 与
	# /etc/os-release PRETTY_NAME（bsp postinst 亦会）。源头已门控，这里对
	# 缓存残留兜底：从官方 base-files 包按真实包内容恢复 banner 文件，
	# os-release 恢复官方符号链接并核验 PRETTY_NAME（不篡改校验记录）。
	local bfver bfdir
	bfver=$(dpkg-query -W -f='${Version}' base-files 2>/dev/null) || _ub_fail "dpkg-query base-files"
	bfdir=$(mktemp -d) || _ub_fail "mktemp"
	( cd "$bfdir" && apt-get download base-files="$bfver" >/dev/null 2>&1 ) || _ub_fail "apt-get download base-files=$bfver"
	dpkg-deb -x "$bfdir"/base-files*.deb "$bfdir/x" || _ub_fail "dpkg-deb -x base-files"
	if [ -f "$bfdir/x/etc/issue" ]; then
		cp "$bfdir/x/etc/issue" /etc/issue
		cp "$bfdir/x/etc/issue.net" /etc/issue.net
	else
		_ub_fail "base-files payload missing /etc/issue"
	fi
	rm -rf "$bfdir"
	local want got
	want=$(awk '$2=="etc/issue"{print $1}' /var/lib/dpkg/info/base-files.md5sums 2>/dev/null)
	got=$(md5sum /etc/issue 2>/dev/null | awk '{print $1}')
	if [ -n "$want" ]; then
		[ "$got" = "$want" ] || _ub_fail "/etc/issue md5 mismatch vs base-files: got=$got want=$want"
		echo "customize-image: official /etc/issue verified md5=$got"
	fi
	if [ -f /usr/lib/os-release ] && [ ! -L /etc/os-release ]; then
		rm -f /etc/os-release
		ln -s /usr/lib/os-release /etc/os-release
	fi
	grep -q '^PRETTY_NAME="Ubuntu' /usr/lib/os-release || _ub_fail "os-release PRETTY_NAME not Ubuntu"
	if [ -f /etc/lsb-release ]; then
		grep -q 'Ubuntu' /etc/lsb-release || _ub_fail "lsb-release not Ubuntu"
	fi

	# 厂商品牌 MOTD 兜底清理（正常路径已在 bsp-cli 打包源头排除；此处幂等）
	rm -f /etc/update-motd.d/10-orangepi-header /etc/update-motd.d/35-orangepi-tips /etc/update-motd.d/41-orangepi-config

	# 官方会话/主题真实有效性核验（文件级，非仅包状态）
	[ -f /usr/share/xsessions/ubuntu.desktop ] || _ub_fail "ubuntu session .desktop missing"
	[ -f /usr/share/themes/Yaru/index.theme ] || _ub_fail "Yaru gtk theme missing"
	[ -f /usr/share/icons/Yaru/index.theme ] || _ub_fail "Yaru icon theme missing"
	# Yaru 四件套逐一验证真实 payload（官方 shell/sound 主题是 session 默认的一部分）
	dpkg -L yaru-theme-gnome-shell 2>/dev/null | grep -q '^/usr/share/gnome-shell/' || _ub_fail "Yaru gnome-shell theme payload missing"
	dpkg -L yaru-theme-sound 2>/dev/null | grep -q '^/usr/share/sounds/Yaru/' || _ub_fail "Yaru sound theme payload missing"

	# GDM 默认会话改为官方 Ubuntu 会话：保留账户文件已有字段，仅更新会话行；
	# 目录缺失必须失败而不是静默跳过。
	mkdir -p /var/lib/AccountsService/users
	[ -d /var/lib/AccountsService/users ] || _ub_fail "AccountsService users dir missing"
	local acct=/var/lib/AccountsService/users/orangepi
	if [ -f "$acct" ]; then
		grep -q '^\[User\]' "$acct" || _ub_fail "AccountsService file missing [User] section"
		sed -i '/^\(X\)\?Session=/d' "$acct"
		printf 'Session=ubuntu\nXSession=ubuntu\n' >> "$acct"
	else
		printf '[User]\nSession=ubuntu\nXSession=ubuntu\nSystemAccount=false\n' > "$acct"
	fi
	grep -q '^Session=ubuntu$' "$acct" || _ub_fail "AccountsService session update failed"
	echo "customize-image: Ubuntu official desktop branding applied"
}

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
	# dwc3 gadget IRQ78 + RT 线程钉 CPU6（A76）：已实测的 RT 节流缓解（非驱动级
	# 修复），见 e902/doc/e902/CONTINUE-20261030-PM-DWC3-RT-CLOSE.md。脚本自带
	# 守卫：IRQ78 非 dwc3 或 CPU6 离线时无副作用，缺 /proc/irq/78 只等待。
	install -D -m 755 $Z/zero3w-usb-irq-pin.sh /usr/local/sbin/zero3w-usb-irq-pin.sh \
		|| { echo "customize-image: Zero3wTweaks FAILED: usb-irq-pin script install"; exit 1; }
	install -m 644 $Z/zero3w-usb-irq-pin.service /etc/systemd/system/zero3w-usb-irq-pin.service \
		|| { echo "customize-image: Zero3wTweaks FAILED: usb-irq-pin unit install"; exit 1; }
	systemctl enable zero3w-usb-irq-pin.service \
		|| { echo "customize-image: Zero3wTweaks FAILED: usb-irq-pin enable"; exit 1; }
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

# ---- RC extras (repair RC builds; no-op when not staged) ----
# Installs private payload staged by distributions.sh from RC_EXTRA_DEBS:
#   *.deb  -> dpkg -i (deps must already exist in the image)
#   cvabi-shim-pkg-*.tar.gz -> extract + run its installer (pin-verified,
#     backup, atomic; touches ONLY /opt/yolov5/{cvabi_wrap.so,yolo-launch.sh})
# Then removes the staging dir so it never ships.
if [[ -d /opt/rc-extra-debs ]]; then
	shopt -s nullglob
	debs=(/opt/rc-extra-debs/*.deb)
	# Fail-stop: staged private debs MUST install (build aborts via
	# customize_image rc propagation). An absent/empty staging dir never
	# reaches this line (guarded above), so default builds are unaffected.
	if [ ${#debs[@]} -gt 0 ]; then dpkg -i "${debs[@]}" || { echo "RC-EXTRA dpkg FAILED (aborting build)"; exit 1; }; fi
	for t in /opt/rc-extra-debs/cvabi-shim-pkg-*.tar.gz; do
		echo "RC-EXTRA shim deferred to finalize-rc-image.sh (post-pack): $t"
	done
	shopt -u nullglob
	# keep the staging dir if the shim tar is still present (install failed):
	# debootstrap.sh retries it after the desktop apt overlay; only clean up
	# when nothing deferred remains.
	compgen -G /opt/rc-extra-debs/cvabi-shim-pkg-*.tar.gz > /dev/null || rm -rf /opt/rc-extra-debs
fi
