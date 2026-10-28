#!/bin/bash
# yolo-launch.sh — pinned launcher for vendor /opt/yolov5/yolov5 + cvabi shim.
# Verifies vendor exe AND OpenCV core/imgproc FULL SHA256 before every run;
# any mismatch => exit 1 (no launch). Per-process LD_PRELOAD only; no global
# .so replacement. The in-.so ctor path check is a coarse guard only — the
# identity guarantee is THIS launcher's hash pin (review-directed wording).
set -u
VENDOR_SHA=5cdd267764dc351b0e28dd82e6e040934129967e5d192da813b2b155564ef2f1
CORE_SHA=89641cd004221797c3f02cc8fd8f31189de7fedfb518db2c2c99dc9d7ec8e375
IMGPROC_SHA=686a8558599ca301bc669a2e3ffccfd50035cd3bacf0fe85b22d20d137adb7b6
SHIM_SO="${SHIM_SO:-/opt/yolov5/cvabi_wrap.so}"
chk(){ sha256sum -c <<<"$2  $1" >/dev/null 2>&1 || { echo "PIN-FAIL: $1"; exit 1; }; }
chk /opt/yolov5/yolov5 "$VENDOR_SHA"
chk /lib/libopencv_core.so.4.5 "$CORE_SHA"
chk /lib/libopencv_imgproc.so.4.5 "$IMGPROC_SHA"
[ -f "$SHIM_SO" ] || { echo "missing $SHIM_SO"; exit 1; }
cd /opt/yolov5
exec env LD_PRELOAD="$SHIM_SO" ./yolov5 "$@"
