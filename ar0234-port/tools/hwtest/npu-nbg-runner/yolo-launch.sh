#!/bin/bash
# yolo-launch.sh v2 — pinned launcher for vendor /opt/yolov5/yolov5 + cvabi shim,
# with a per-run USER-PRIVATE workspace so normal (non-root) users can run it:
# the vendor app hardcodes cwd-relative "result.png" (imwrite) and /opt/yolov5
# is root-owned, so the previous `cd /opt/yolov5` failed for normal users with
# permission denied. Fix = run with cwd in a fresh 0700 workspace owned by the
# invoking user; result.png lands there. NO chmod/chown of the vendor tree, no
# root-only path, no global LD_PRELOAD (still per-process only).
#
# Pins unchanged: vendor exe AND OpenCV core/imgproc FULL SHA256 verified before
# every run; any mismatch => exit 1 (no launch). The in-.so ctor path check is
# a coarse guard only — the identity guarantee is THIS launcher's hash pin.
#
# Call compatibility (v1 semantics preserved):
#   yolo-launch.sh model/yolov5.nb input_data/dog.jpg   (relative to /opt/yolov5)
#   yolo-launch.sh /abs/model.nb /abs/img.jpg           (absolute)
# Argument resolution per path-like arg: if it exists relative to the CURRENT
# cwd it is absolutized as-is (user's own file wins); else if it exists under
# /opt/yolov5 it is absolutized against the vendor dir (v1 compat, since v1
# effectively resolved args against the post-`cd` cwd); otherwise passed
# through literally (flags etc.). Empty args are passed through untouched.
# Static evidence for the relative-asset set (strings on pinned vendor exe,
# SHA 5cdd2677…): the ONLY bare relative filename is "result.png"; the
# %s.input_N/%s.output_N dump names derive from the (now absolutized) args
# and are not produced by the documented 2-arg CLI (no *.txt in the vendor
# dir after the verified root runs).
#
# Workspace: one fresh dir per run under ${YOLO_OUT_DIR:-$HOME/yolov5-runs}
# (mktemp -d, mode 0700) => concurrent runs are isolated and results are
# locatable (workspace path printed to stderr before launch). On nonzero
# vendor rc the workspace is removed unless YOLO_KEEP=1; the vendor rc is
# propagated either way. v1 used exec; v2 runs the vendor app as a child so
# cleanup is possible — same foreground signal behavior for interactive use.
set -u
VENDOR_DIR=/opt/yolov5
VENDOR_SHA=5cdd267764dc351b0e28dd82e6e040934129967e5d192da813b2b155564ef2f1
CORE_SHA=89641cd004221797c3f02cc8fd8f31189de7fedfb518db2c2c99dc9d7ec8e375
IMGPROC_SHA=686a8558599ca301bc669a2e3ffccfd50035cd3bacf0fe85b22d20d137adb7b6
SHIM_SO="${SHIM_SO:-$VENDOR_DIR/cvabi_wrap.so}"
chk(){ sha256sum -c <<<"$2  $1" >/dev/null 2>&1 || { echo "PIN-FAIL: $1"; exit 1; }; }
chk "$VENDOR_DIR/yolov5" "$VENDOR_SHA"
chk /lib/libopencv_core.so.4.5 "$CORE_SHA"
chk /lib/libopencv_imgproc.so.4.5 "$IMGPROC_SHA"
[ -f "$SHIM_SO" ] || { echo "missing $SHIM_SO"; exit 1; }
# absolutize path-like args (cwd-existing first, then vendor-relative)
ARGS=()
for a in "$@"; do
  if [ -n "$a" ] && [ -e "$a" ]; then
    ARGS+=("$(realpath -e -- "$a")")
  elif [ -n "$a" ] && [ "${a:0:1}" != "/" ] && [ -e "$VENDOR_DIR/$a" ]; then
    ARGS+=("$VENDOR_DIR/$a")
  else
    ARGS+=("$a")
  fi
done
# per-run private workspace (0700, unique => concurrency-safe)
BASE="${YOLO_OUT_DIR:-${HOME:?HOME unset (set YOLO_OUT_DIR)}/yolov5-runs}"
mkdir -m 0700 -p -- "$BASE" || { echo "yolo-launch: cannot create $BASE"; exit 1; }
RUN=$(mktemp -d "$BASE/run-XXXXXXXX") || { echo "yolo-launch: mktemp under $BASE failed"; exit 1; }
echo "yolo-launch: workspace $RUN (result.png lands here)" >&2
cd -- "$RUN" || { echo "yolo-launch: cannot enter $RUN"; rm -rf -- "$RUN"; exit 1; }
LD_PRELOAD="$SHIM_SO" "$VENDOR_DIR/yolov5" "${ARGS[@]}"
rc=$?
if [ "$rc" -ne 0 ] && [ "${YOLO_KEEP:-0}" != "1" ]; then
  chmod -R u+rwx -- "$RUN" 2>/dev/null
  rm -rf -- "$RUN"
  echo "yolo-launch: vendor rc=$rc; workspace removed (set YOLO_KEEP=1 to keep)" >&2
elif [ "$rc" -ne 0 ]; then
  echo "yolo-launch: vendor rc=$rc; workspace kept" >&2
fi
exit "$rc"
