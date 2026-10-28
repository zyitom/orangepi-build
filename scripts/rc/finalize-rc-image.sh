#!/bin/bash
# finalize-rc-image.sh — post-pack RC image finalizer (tracked; Codex-reviewed).
# Installs the private CVABI shim into a freshly BUILT regular .img file and
# removes the RC_EXTRA_DEBS staging dir, then rewrites the .img.sha sidecar.
#
# SAFETY BOUNDARIES (hard):
#   * The argument MUST be an existing REGULAR file ending in .img (no symlink,
#     no block device, no directory, no /dev path, no other extension).
#   * The image is never flashed; only a loop device on this file is used.
#   * Read-only pin verification happens FIRST (vendor exe + OpenCV full SHAs
#     must match the frozen table against the FINAL image content); any
#     mismatch aborts with rc=1 and zero writes.
#   * Only OUR two files under <root>/opt/yolov5 are installed (atomic rename
#     after staging) and only /opt/rc-extra-debs is removed. Nothing else in
#     the image is touched.
# Run inside a privileged arm64 container that bind-mounts the image dir rw.
set -euo pipefail
IMG="${1:?usage: finalize-rc-image.sh <path/to/image.img>  (regular file only)}"
TAR="${2:?usage: finalize-rc-image.sh <img> <cvabi-shim-pkg-*.tar.gz>}"
fail(){ echo "finalize-rc-image: FAIL: $*" >&2; exit 1; }
case "$IMG" in /*) ;; *) fail "IMG must be an absolute path";; esac
case "$IMG" in *.img) ;; *) fail "IMG must end in .img";; esac
[[ -f "$IMG" && ! -L "$IMG" && ! -b "$IMG" && ! -c "$IMG" ]] || fail "IMG is not a regular file: $IMG"
[[ -f "$TAR" && ! -L "$TAR" ]] || fail "TAR is not a regular file: $TAR"
VENDOR_SHA=5cdd267764dc351b0e28dd82e6e040934129967e5d192da813b2b155564ef2f1
CORE_SHA=89641cd004221797c3f02cc8fd8f31189de7fedfb518db2c2c99dc9d7ec8e375
IMGPROC_SHA=686a8558599ca301bc669a2e3ffccfd50035cd3bacf0fe85b22d20d137adb7b6
SHIM_SHA=edb9a65400ce9fc6d657bc9ef9880437eaae80c0460ea74952387ff81599b474
LAUNCH_SHA=63a39a749defccd75d70a3818538b84a5bced5471cc43b554f4a9cf30dc19213
# Known package only: exact member whitelist (no arbitrary tar accepted)
PKG_MEMBERS="README.txt SHA256SUMS cvabi-wrap.c cvabi_wrap.so install-cvabi-shim.sh yolo-launch.sh"
# MBR partition validation: entry #1 must be a 0x83 (Linux) partition whose
# start/length cover the assumed offset — no blind hardcoded trust.
python3 - "$IMG" <<'PY' || fail "MBR partition validation"
import sys,struct,os
d=open(sys.argv[1],'rb').read(512)
assert d[510:512]==b'\x55\xaa', 'MBR signature'
e=d[446:462]  # partition entry 1: status(1) CHS(3) type(1) CHS(3) LBA(4) nsec(4)
ptype=e[4]; lba,nsec=struct.unpack('<II',e[8:16])
assert ptype==0x83, 'p1 not Linux (0x83): %#x'%ptype
sz=(os.stat(sys.argv[1]).st_size//512)  # metadata only (no 8GB read)
assert lba==65536, 'p1 start LBA %d != 65536'%lba
assert 0 < nsec <= sz-lba, 'p1 length %d invalid'%nsec
print('MBR p1: type=0x83 start=%d nsec=%d (validated)'%(lba,nsec))
PY
SZ=$(stat -c %s "$IMG"); SECT=$((SZ/512)); START=65536
[[ $SECT -gt $START ]] || fail "image too small / unexpected layout"
MNT=""; LOOP=""; X=""
MNT=$(mktemp -d)
cleanup(){ [ -n "$MNT" ] && { umount "$MNT" 2>/dev/null || umount -l "$MNT" 2>/dev/null || true; }; [ -n "$LOOP" ] && losetup -d "$LOOP" 2>/dev/null || true; [ -n "$X" ] && rm -rf "$X" 2>/dev/null || true; [ -n "$MNT" ] && rmdir "$MNT" 2>/dev/null || true; return 0; }
trap cleanup EXIT
# ---- phase 1: read-only pin verification on the FINAL image content ----
LOOP=$(losetup -r -o $(( START*512 )) --sizelimit $(( (SECT-START)*512 )) -f --show "$IMG") || fail "ro losetup"
mount -o ro,noload "$LOOP" "$MNT" || fail "ro mount"
chk(){ sha256sum -c <<<"$2  $MNT/$1" >/dev/null 2>&1 || fail "PIN-FAIL (read-only phase): $1"; }
chk opt/yolov5/yolov5 "$VENDOR_SHA"
chk lib/libopencv_core.so.4.5 "$CORE_SHA"
chk lib/libopencv_imgproc.so.4.5 "$IMGPROC_SHA"
echo "pins OK on final image (ro phase)"
umount "$MNT"; losetup -d "$LOOP"; LOOP=""
# ---- phase 2: staged extraction + shim source verification ----
X=$(mktemp -d)
# member whitelist + manifest verification BEFORE extraction
MEMBERS=$(tar -tzf "$TAR" | sed 's|^[^/]*/||' | grep -v '^$' | LC_ALL=C sort | tr '\n' ' ' | sed 's/ $//')
[ "$MEMBERS" = "$PKG_MEMBERS" ] || fail "tar member set not the known package: [$MEMBERS]"
tar -xzf "$TAR" -C "$X"
D="$X/$(ls "$X")"
( cd "$X" && sha256sum -c "$D/SHA256SUMS" ) >/dev/null 2>&1 || fail "package SHA256SUMS verify failed"
sha256sum -c <<<"$SHIM_SHA  $D/cvabi_wrap.so" >/dev/null 2>&1 || fail "shim source SHA mismatch"
sha256sum -c <<<"$LAUNCH_SHA  $D/yolo-launch.sh" >/dev/null 2>&1 || fail "launcher SHA mismatch (not the tracked one)"
grep -q "686a8558599ca301bc669a2e3ffccfd50035cd3bacf0fe85b22d20d137adb7b6" "$D/install-cvabi-shim.sh" || fail "packaged installer pin not the verified imgproc value"
# ---- phase 3: rw install of OUR two files + staging cleanup ----
LOOP=$(losetup -o $(( START*512 )) --sizelimit $(( (SECT-START)*512 )) -f --show "$IMG") || fail "rw losetup"
mount -o rw "$LOOP" "$MNT" || fail "rw mount"
install -m 0755 "$D/yolo-launch.sh" "$MNT/opt/yolov5/.yolo-launch.sh.new"
install -m 0755 "$D/cvabi_wrap.so"  "$MNT/opt/yolov5/.cvabi_wrap.so.new"
mv -f "$MNT/opt/yolov5/.yolo-launch.sh.new" "$MNT/opt/yolov5/yolo-launch.sh"
mv -f "$MNT/opt/yolov5/.cvabi_wrap.so.new"  "$MNT/opt/yolov5/cvabi_wrap.so"
sha256sum -c <<<"$SHIM_SHA  $MNT/opt/yolov5/cvabi_wrap.so" >/dev/null 2>&1 || fail "post-install shim SHA"
rm -rf "$MNT/opt/rc-extra-debs"
sync; umount "$MNT"; losetup -d "$LOOP"; LOOP=""
rm -rf "$X"
# ---- phase 4: sidecar recompute ----
cd "$(dirname "$IMG")"
sha256sum "$(basename "$IMG")" > "$(basename "$IMG").sha"
echo "finalize-rc-image: OK"; sha256sum "$IMG"
