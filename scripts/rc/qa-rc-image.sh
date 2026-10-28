#!/bin/bash
# qa-rc-image.sh — STRICT read-only offline QA for CE3 RC images (tracked).
# usage: qa-rc-image.sh <board:zero|a7z> <img> <expectedImgSha> <kernelImageSha> <configSha> <p1koSha> <exact-kernel-deb> <packager-script-with-FROZEN_R3>
# Identity: FULL sha256 of the .img must equal expected AND the sidecar value.
# Cleanup: EXIT trap always umounts/detaches its own loop and removes temp dirs.
# Mesa table: parsed at runtime from the frozen packager FROZEN_R3 (no hand-copied
# hashes); every value asserted 64-hex. Board deb is the exact file passed in.
# Camera (zero only): exact postinst-contract checks — fdtget sensor@5812000
# sensor0_mname==ar0234_mipi & sensor0_isp_used==1, sensor@5812020 status==disabled,
# .orig-ar0234-camera backup present, ar0234-3ad.service enablement symlink,
# dpkg configured. No runtime/sensor-operation claims are made.
set -euo pipefail
BOARD="$1"; IMG="$2"; WANT_SHA="$3"; WANT_KIMG="$4"; WANT_CFG="$5"; WANT_P1="$6"; KDEB="$7"; PACKAGER="$8"
FAIL=0
MNT=""; LOOP=""; KX=""; PP=""
cleanup(){ [ -n "$MNT" ] && { umount "$MNT" 2>/dev/null || umount -l "$MNT" 2>/dev/null || true; }; [ -n "$LOOP" ] && losetup -d "$LOOP" 2>/dev/null || true; [ -n "$KX" ] && rm -rf "$KX" 2>/dev/null || true; [ -n "$PP" ] && rm -f "$PP" 2>/dev/null || true; [ -n "$MNT" ] && rmdir "$MNT" 2>/dev/null || true; return 0; }
trap cleanup EXIT
note(){ echo "[$1] $2"; if [ "$1" = FAIL ]; then FAIL=1; fi; return 0; }
echo "board=$BOARD img=$IMG"
# ---- identity: FULL sha256 of the image vs expected AND sidecar ----
GOT=$(sha256sum "$IMG" | cut -d' ' -f1)
[ "$GOT" = "$WANT_SHA" ] && note OK "FULL image sha256 == expected ($GOT)" || note FAIL "image sha256 $GOT != $WANT_SHA"
SIDE=$(awk '{print $1}' "$IMG.sha")
[ "$SIDE" = "$WANT_SHA" ] && note OK "sidecar sha == expected" || note FAIL "sidecar $SIDE != $WANT_SHA"
# ---- frozen mesa table parsed from the packager (authoritative), 64-hex asserted ----
declare -A FR
NFR=0
while IFS= read -r line; do
  k=$(printf "%s" "$line" | cut -d] -f1 | tr -d ' [ "')
  v=$(printf "%s" "$line" | sed 's/.*]=//; s/"//g')
  case "$k" in lib/*|share/*) FR["$k"]="$v"; NFR=$((NFR+1));; esac
done < <(sed -n '/declare -A FROZEN_R3/,/^)/p' "$PACKAGER" | grep -E '\]="?[0-9a-f]{64}"?$')
if [ "$NFR" -lt 5 ]; then note FAIL "FROZEN_R3 parse got $NFR entries"; exit 1; fi
BADFR=0
for k in "${!FR[@]}"; do [ "${#FR[$k]}" = 64 ] || { note FAIL "FR[$k] not 64-hex"; BADFR=1; }; done
[ "$BADFR" = 0 ] && note OK "FROZEN_R3 parsed from packager ($NFR entries, all 64-hex)"
# ---- mount (ro,noload evidence) ----
SZ=$(stat -c %s "$IMG"); SECT=$((SZ/512)); START=65536
MNT=$(mktemp -d)
LOOP=$(losetup -r -o $(( START*512 )) --sizelimit $(( (SECT-START)*512 )) -f --show "$IMG") || { note FAIL "losetup"; exit 1; }
mount -o ro,noload "$LOOP" "$MNT" || { note FAIL "mount"; exit 1; }
MOPTS=$(grep " $MNT ext4 " /proc/mounts | head -1 | awk '{print $4}')
{ echo "$MOPTS" | grep -qw ro && { echo "$MOPTS" | grep -qw noload || echo "$MOPTS" | grep -qw norecovery; }; } && note OK "mount opts evidence: $MOPTS" || note FAIL "mount opts: $MOPTS"
R=$MNT; KV=6.6.98-rt58-sun60iw2
# ---- kernel identity vs the EXACT shipped deb payload ----
[ -f "$KDEB" ] || { note FAIL "kernel deb missing: $KDEB"; exit 1; }
KX=$(mktemp -d); dpkg-deb -x "$KDEB" "$KX"  # cleaned by EXIT trap
for f in vmlinux System.map config; do
  a=$(sha256sum "$R/boot/$f-$KV" 2>/dev/null | cut -d' ' -f1)
  b=$(sha256sum "$KX/boot/$f-$KV" 2>/dev/null | cut -d' ' -f1)
  [ "$a" = "$b" ] && note OK "boot/$f == deb payload ($a)" || note FAIL "boot/$f: img=$a deb=$b"
done
[ "$(sha256sum "$KX/boot/config-$KV" | cut -d' ' -f1)" = "$WANT_CFG" ] && note OK "config sha == expected" || note FAIL "config sha"
grep -qm1 "^CONFIG_TMPFS_POSIX_ACL=y" "$KX/boot/config-$KV" && note OK "config CONFIG_TMPFS_POSIX_ACL=y" || note FAIL "config missing CONFIG_TMPFS_POSIX_ACL=y"
[ "$(sha256sum "$KX/boot/vmlinux-$KV" | cut -d' ' -f1)" = "$WANT_KIMG" ] && note OK "kernel Image sha == expected" || note FAIL "kernel Image sha"
BN=$(strings "$R/boot/vmlinux-$KV" | grep -m1 "Linux version $KV" || true)
case "$BN" in *"SMP PREEMPT_RT"*) note OK "banner: $BN";; *) note FAIL "banner: ${BN:-none}";; esac
# ---- uImage: header magic + BOTH CRC32s recomputed ----
U=$R/boot/uImage
python3 - "$U" <<'PY' && note OK "uImage magic+hcrc+dcrc recomputed OK" || note FAIL "uImage CRC/magic"
import sys,zlib,struct
d=open(sys.argv[1],'rb').read()
assert d[:4]==b'\x27\x05\x19\x56'
hcrc,ts,dsz,load,ep,dcrc=struct.unpack(">6I",d[4:28])
h=bytearray(d[:64]); h[4:8]=b'\x00\x00\x00\x00'
assert zlib.crc32(h)&0xffffffff==hcrc
assert zlib.crc32(d[64:])&0xffffffff==dcrc
assert dsz==len(d)-64
print("  hcrc=%08x dcrc=%08x size=%d load=%08x ep=%08x"%(hcrc,dcrc,dsz,load,ep))
assert load==0x41000000 and ep==0x41000000
PY
[ "$(stat -c %s "$U")" -eq $(( $(stat -c %s "$R/boot/vmlinux-$KV") + 64 )) ] && note OK "uImage size == payload+64" || note FAIL "uImage size"
PP=$(mktemp); P="$PP"; dd if="$U" of="$P" bs=64 skip=1 status=none
[ "$(sha256sum "$P" | cut -d' ' -f1)" = "$WANT_KIMG" ] && note OK "uImage payload == kernel" || note FAIL "uImage payload"
rm -f "$P"; PP=""
# ---- modules + P1 at depmod-selected path ----
MD=$R/lib/modules/$KV
[ -f "$MD/modules.dep" ] && note OK "modules.dep" || note FAIL "modules.dep"
P1=$(grep -m1 "pvrsrvkm" "$MD/modules.dep" | cut -d: -f1)
h=$(sha256sum "$MD/$P1" 2>/dev/null | cut -d' ' -f1)
[ "$h" = "$WANT_P1" ] && note OK "P1 at depmod path ($P1, $h)" || note FAIL "P1 $P1: $h"
# ---- DTB: the bootenv-selected exact file ----
FDT=$(sed -n 's/^fdtfile=//p' "$R/boot/orangepiEnv.txt" | tail -1)
[ -n "$FDT" ] || FDT=$(strings "$R/boot/boot.scr" | grep -oE '[a-zA-Z0-9/_.-]+\.dtb' | head -1)
[ -f "$R/boot/dtb-$KV/$FDT" ] && note OK "active DTB = bootenv fdtfile: $FDT" || note FAIL "active DTB $FDT"
# ---- desktop/brand ----
pkgstat(){ awk -v p="$1" '$1=="Package:"&&$2==p{f=1} f&&$1=="Status:"{print; exit}' "$R/var/lib/dpkg/status"; }
pkgver(){ awk -v p="$1" '$1=="Package:"&&$2==p{f=1} f&&$1=="Version:"{print $2; exit}' "$R/var/lib/dpkg/status"; }
for p in ubuntu-session gnome-shell; do
  pkgstat $p | grep -q "install ok installed" && note OK "$p installed" || note FAIL "$p: $(pkgstat $p)"
done
BMP=$(sha256sum "$R/boot/boot.bmp" 2>/dev/null | cut -d' ' -f1)
[ "$BMP" = "8d2df5f20a826c19b1acdb671f7db1e8a04b97e1b74aa2b941d136901977eef7" ] && note OK "boot.bmp == official Ubuntu watermark fullSHA" || note FAIL "boot.bmp: $BMP"
# ---- system mesa/GLVND untouched: md5 vs the image's OWN dpkg records ----
for pkg in libegl-mesa0 libgbm1 libegl1 libgles2 libglvnd0; do
  f=$(ls "$R/var/lib/dpkg/info/$pkg:"*.md5sums 2>/dev/null | head -1)
  if [ -n "$f" ]; then
    bad=$( cd "$R" && md5sum -c "$f" 2>/dev/null | grep -cv ': OK$' || true )
    [ "$bad" = "0" ] && note OK "$pkg: every file matches own dpkg md5 (untouched)" || note FAIL "$pkg md5 mismatches: $bad"
  else note FAIL "no md5sums record for $pkg"; fi
done
# ---- kernel deb + private deb versions/Status + FULL Depends installed ----
pkgstat linux-image-current-sun60iw2 | grep -q "install ok installed" && note OK "kernel deb installed ($(pkgver linux-image-current-sun60iw2))" || note FAIL "kernel deb: $(pkgstat linux-image-current-sun60iw2)"
KDEB_VER=$(dpkg-deb -f "$KDEB" Version 2>/dev/null || true)
[ -n "$KDEB_VER" ] && [ "$(pkgver linux-image-current-sun60iw2)" = "$KDEB_VER" ] && note OK "kernel dpkg Version == exact KDEB Version ($KDEB_VER)" || note FAIL "kernel dpkg Version $(pkgver linux-image-current-sun60iw2) != exact KDEB Version ${KDEB_VER:-unparseable}"
[ "$(pkgver a733-mesa2507)" = "25.0.7-r3" ] && note OK "a733-mesa2507 25.0.7-r3" || note FAIL "a733-mesa2507: $(pkgver a733-mesa2507)"
DEPS=$(dpkg-deb -f "$KDEB" Package >/dev/null 2>&1 && dpkg-deb -f /dev/null 2>/dev/null; awk '/^Package: a733-mesa2507$/{f=1} f&&/^Depends:/{sub(/^Depends: /,""); gsub(/,/,""); print; exit}' "$R/var/lib/dpkg/status")
miss=0
for dep in $DEPS; do pkgstat "$dep" | grep -q "install ok installed" || { note FAIL "a733 dep not installed: $dep"; miss=1; }; done
[ -n "$DEPS" ] && [ $miss = 0 ] && note OK "a733 all Depends 'install ok installed' in image"
# ---- private mesa chain from FROZEN_R3 ----
for f in "${!FR[@]}"; do
  h=$(sha256sum "$R/opt/a733-mesa2507/$f" 2>/dev/null | cut -d' ' -f1)
  [ "$h" = "${FR[$f]}" ] && note OK "mesa $f == FROZEN_R3" || note FAIL "mesa $f: $h"
done
[ -x "$R/usr/bin/a733-wayland-run" ] && note OK "a733-wayland-run" || note FAIL "launcher"
grep -qm1 "library_path" "$R/opt/a733-mesa2507/share/glvnd/egl_vendor.d/50_mesa.json" && note OK "vendor json" || note FAIL "vendor json"
ls "$R/opt/a733-mesa2507/aliases/" | grep -q "^libEGL.so.1$" && note OK "GLVND aliases" || note FAIL "aliases"
for l in libEGL.so.1.1.0 libGLESv2.so.2.1.0 libGLdispatch.so.0.0.0; do [ -f "$R/usr/lib/aarch64-linux-gnu/$l" ] && note OK "system GLVND real file $l" || note FAIL "system GLVND $l"; done
# ---- NPU pins + shim + launcher ----
for c in "opt/yolov5/yolov5 5cdd267764dc351b0e28dd82e6e040934129967e5d192da813b2b155564ef2f1" "lib/libopencv_core.so.4.5 89641cd004221797c3f02cc8fd8f31189de7fedfb518db2c2c99dc9d7ec8e375" "lib/libopencv_imgproc.so.4.5 686a8558599ca301bc669a2e3ffccfd50035cd3bacf0fe85b22d20d137adb7b6" "opt/yolov5/cvabi_wrap.so ce597494b08b82e2de7ea26633f386e055785f20effbc3c3dbb0f71c706e1780"; do
  set -- $c; sha256sum -c <<<"$2  $R/$1" >/dev/null 2>&1 && note OK "pin $1" || note FAIL "pin $1"
done
sha256sum -c <<<"e691e95a47219d3f06c091535fbdb2076693a15418dede5963ab002c0e8e7350  $R/opt/yolov5/yolo-launch.sh" >/dev/null 2>&1 && note OK "yolo-launch.sh == full sha pin e691e95a…" || note FAIL "yolo-launch.sh sha != pinned e691e95a…"
[ -d "$R/opt/rc-extra-debs" ] && note FAIL "staging leftovers" || note OK "no staging leftovers"
# ---- camera: ZERO only, exact postinst contract ----
if [ "$BOARD" = zero ]; then
  pkgstat ar0234-camera | grep -q "install ok installed" && note OK "ar0234-camera configured" || note FAIL "ar0234-camera: $(pkgstat ar0234-camera)"
  DTB=$R/boot/dtb/allwinner/sun60i-a733-orangepi-zero3w.dtb
  [ -f "$DTB.orig-ar0234-camera" ] && note OK "dtb backup .orig-ar0234-camera present" || note FAIL "dtb backup missing"
  VIND=/soc@3000000/vind@5800800
  v=$(fdtget "$DTB" "$VIND/sensor@5812000" sensor0_mname 2>/dev/null || true)
  [ "$v" = "ar0234_mipi" ] && note OK "sensor@5812000 sensor0_mname == ar0234_mipi" || note FAIL "sensor0_mname: ${v:-unset}"
  v=$(fdtget "$DTB" "$VIND/sensor@5812000" sensor0_isp_used 2>/dev/null || true)
  [ "$v" = "1" ] && note OK "sensor@5812000 sensor0_isp_used == 1" || note FAIL "sensor0_isp_used: ${v:-unset}"
  v=$(fdtget "$DTB" "$VIND/sensor@5812020" status 2>/dev/null || true)
  [ "$v" = "disabled" ] && note OK "sensor@5812020 status == disabled (MIPI-B off)" || note FAIL "sensor@5812020 status: ${v:-unset}"
  [ -L "$R/etc/systemd/system/multi-user.target.wants/ar0234-3ad.service" ] && note OK "ar0234-3ad.service enabled (wants symlink)" || note FAIL "3ad service not enabled"
  echo "note: static DT/dpkg/service evidence only — no sensor runtime claims"
else
  echo "camera: not checked (A7Z camera untested by design)"
fi
umount "$MNT"; losetup -d "$LOOP"; LOOP=""; MNT=""
echo "QA_FAIL_FLAG=$FAIL"; exit $FAIL
