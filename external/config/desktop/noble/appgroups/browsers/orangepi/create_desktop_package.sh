# install optimized browser configurations
# Ubuntu 官方桌面品牌 profile（noble+orangepizero3w/cubiea7z）：chromium-browser
# 已由 preset PACKAGE_LIST_RM 从该 profile 排除，不再打包厂商浏览器配置；
# 其它板卡保持原行为。
case "${BOARD}" in
	orangepizero3w|cubiea7z) ;;
	*)
		cp "${EXTER}"/packages/blobs/desktop/chromium.conf "${destination}"/etc/orangepi
		cp "${EXTER}"/packages/blobs/desktop/firefox.conf  "${destination}"/etc/orangepi
		cp -R "${EXTER}"/packages/blobs/desktop/chromium "${destination}"/etc/orangepi
		;;
esac
