#!/bin/bash
# install-cvabi-shim.sh — PRIVATE candidate installer (uncommitted; pending Codex review).
# Installs ONLY our two files into /opt/yolov5 on the TARGET BOARD (noble arm64):
#   cvabi_wrap.so + yolo-launch.sh. Verifies ALL identity pins BEFORE any write;
#   backs up any prior private copies to a unique dir; stages then atomically renames.
# NEVER touches the vendor yolov5 binary, OpenCV libs, system libs, or global preload.
set -euo pipefail
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
DEST=/opt/yolov5
VENDOR_SHA=5cdd267764dc351b0e28dd82e6e040934129967e5d192da813b2b155564ef2f1
CORE_SHA=89641cd004221797c3f02cc8fd8f31189de7fedfb518db2c2c99dc9d7ec8e375
IMGPROC_SHA=686a8558599ca301bc669a2e3ffccfd50035cd5bacf0fe85b22d20d137adb7b6
SHIM_SHA=edb9a65400ce9fc6d657bc9ef9880437eaae80c0460ea74952387ff81599b474
LAUNCH_SHA="$(sha256sum "$SRC_DIR/yolo-launch.sh" | awk '{print $1}')"
chk(){ sha256sum -c <<<"$2  $1" >/dev/null 2>&1 || { echo "PIN-FAIL: $1 (want $2)"; exit 1; }; }
# 1) source-set pins
chk "$SRC_DIR/cvabi_wrap.so"    "$SHIM_SHA"
[ -f "$SRC_DIR/yolo-launch.sh" ] || { echo "missing yolo-launch.sh"; exit 1; }
# 2) TARGET board pins (vendor exe + OpenCV, same pins as launcher)
chk "$DEST/yolov5"               "$VENDOR_SHA"
chk /lib/libopencv_core.so.4.5   "$CORE_SHA"
chk /lib/libopencv_imgproc.so.4.5 "$IMGPROC_SHA"
# 3) unique backup of OUR previous files only (never vendor)
BK="$DEST/cvabi-shim-backup-$(date -u +%Y%m%dT%H%M%SZ)"
for f in cvabi_wrap.so yolo-launch.sh; do
  if [ -e "$DEST/$f" ]; then mkdir -p "$BK"; cp -a "$DEST/$f" "$BK/$f"; fi
done
[ -d "$BK" ] && echo "backup: $BK"
# 4) stage + atomic rename (same filesystem)
install -m 0755 "$SRC_DIR/yolo-launch.sh" "$DEST/.yolo-launch.sh.new"
install -m 0755 "$SRC_DIR/cvabi_wrap.so"  "$DEST/.cvabi_wrap.so.new"
mv -f "$DEST/.yolo-launch.sh.new" "$DEST/yolo-launch.sh"
mv -f "$DEST/.cvabi_wrap.so.new"  "$DEST/cvabi_wrap.so"
# 5) post-verify
chk "$DEST/cvabi_wrap.so" "$SHIM_SHA"
echo "installed: $DEST/cvabi_wrap.so ($SHIM_SHA) + $DEST/yolo-launch.sh ($LAUNCH_SHA)"
echo "vendor/OpenCV untouched; per-process LD_PRELOAD only via yolo-launch.sh"
echo "rollback: restore from $BK (if any) or delete both files; no other state"
