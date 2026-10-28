#!/bin/bash
# install-cvabi-shim.sh — PRIVATE shim installer (tracked).
# Installs ONLY our two files into /opt/yolov5 on the TARGET BOARD (noble arm64):
#   cvabi_wrap.so + yolo-launch.sh. Verifies ALL identity pins BEFORE any write
#   (fail-closed); backs up prior private copies to a unique dir; stages then
#   atomically renames. NEVER touches the vendor binary, OpenCV libs, system
#   libs, or global preload.
# Product shim pin (v5 line, 2026-10-28): ce597494… (source cvabi-wrap.c
# 36249fc3…, board A/B/C all PASS); launcher remains e691e95a… (tracked,
# hashed dynamically at install time). The CE4-base/updater preflight pin for
# cvabi_wrap.so stays edb9a654… — that is the PREDECESSOR image baseline, not
# this product pin.
# Isolated-test overrides (minimal, default = real board):
#   CVABI_ROOT : rootfs prefix for all target paths (default "/", real board).
#   CVABI_DEST : absolute install dir (default /opt/yolov5).
# Both must be absolute; CVABI_ROOT must be an existing directory; "/" only
# allowed with the default DEST.
set -euo pipefail
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
ROOT="${CVABI_ROOT:-/}"
DEST="${CVABI_DEST:-/opt/yolov5}"
case "$ROOT" in /*) ;; *) echo "CVABI_ROOT must be absolute"; exit 1;; esac
case "$DEST" in /*) ;; *) echo "CVABI_DEST must be absolute"; exit 1;; esac
case "$ROOT" in *..*) echo "CVABI_ROOT must not contain .."; exit 1;; esac
case "$DEST" in *..*) echo "CVABI_DEST must not contain .."; exit 1;; esac
[ "$ROOT" = "/" ] && [ "$DEST" != "/opt/yolov5" ] && { echo "refusing non-default DEST with root=/"; exit 1; }
[ -d "$ROOT" ] && [ ! -L "$ROOT" ] || { echo "CVABI_ROOT not a real directory: $ROOT"; exit 1; }
# resolved-root containment: DEST must stay inside ROOT when ROOT != /
if [ "$ROOT" != "/" ]; then
  RR=$(realpath -e "$ROOT") || exit 1
  mkdir -p "$ROOT$DEST" 2>/dev/null || { echo "DEST not creatible under ROOT"; exit 1; }
  RD=$(realpath -e "$ROOT$DEST") || exit 1
  case "$RD" in "$RR"/*) ;; *) echo "DEST escapes ROOT (resolved $RD)"; exit 1;; esac
fi
VENDOR_SHA=5cdd267764dc351b0e28dd82e6e040934129967e5d192da813b2b155564ef2f1
CORE_SHA=89641cd004221797c3f02cc8fd8f31189de7fedfb518db2c2c99dc9d7ec8e375
IMGPROC_SHA=686a8558599ca301bc669a2e3ffccfd50035cd3bacf0fe85b22d20d137adb7b6
SHIM_SHA=ce597494b08b82e2de7ea26633f386e055785f20effbc3c3dbb0f71c706e1780
LAUNCH_SHA="$(sha256sum "$SRC_DIR/yolo-launch.sh" | awk '{print $1}')"
chk(){ sha256sum -c <<<"$2  $1" >/dev/null 2>&1 || { echo "PIN-FAIL: $1 (want $2)"; exit 1; }; }
# 1) source-set pins
chk "$SRC_DIR/cvabi_wrap.so" "$SHIM_SHA"
[ -f "$SRC_DIR/yolo-launch.sh" ] || { echo "missing yolo-launch.sh"; exit 1; }
# 2) TARGET board pins (vendor exe + OpenCV, identical to launcher pins;
#    IMGPROC verified byte-exact against the real offline rootfs files)
chk "$ROOT$DEST/yolov5"                 "$VENDOR_SHA"
chk "$ROOT/lib/libopencv_core.so.4.5"   "$CORE_SHA"
chk "$ROOT/lib/libopencv_imgproc.so.4.5" "$IMGPROC_SHA"
# 3) unique backup of OUR previous files only (never vendor)
# unique backup dir (mktemp) — no same-second collision overwrite
BK="$(mktemp -d "$ROOT$DEST/cvabi-shim-backup-XXXXXXXX")"
for f in cvabi_wrap.so yolo-launch.sh; do
  if [ -e "$ROOT$DEST/$f" ]; then mkdir -p "$BK"; cp -a "$ROOT$DEST/$f" "$BK/$f"; fi
done
[ -d "$BK" ] && echo "backup: $BK"
# 4) stage + atomic rename (same filesystem)
install -m 0755 "$SRC_DIR/yolo-launch.sh" "$ROOT$DEST/.yolo-launch.sh.new"
install -m 0755 "$SRC_DIR/cvabi_wrap.so"  "$ROOT$DEST/.cvabi_wrap.so.new"
mv -f "$ROOT$DEST/.yolo-launch.sh.new" "$ROOT$DEST/yolo-launch.sh"
mv -f "$ROOT$DEST/.cvabi_wrap.so.new"  "$ROOT$DEST/cvabi_wrap.so"
# 5) post-verify
chk "$ROOT$DEST/cvabi_wrap.so" "$SHIM_SHA"
echo "installed: $ROOT$DEST/cvabi_wrap.so ($SHIM_SHA) + $ROOT$DEST/yolo-launch.sh ($LAUNCH_SHA)"
echo "vendor/OpenCV untouched; per-process LD_PRELOAD only via yolo-launch.sh"
echo "rollback: restore from $BK (if any) or delete both files; no other state"
