#!/bin/bash
# yolo-launch.sh v2.1 — pinned launcher for vendor /opt/yolov5/yolov5 + cvabi
# shim, with a per-run USER-PRIVATE workspace so normal (non-root) users can
# run it. Board evidence (exec lane): vendor returns rc=0 EVEN WHEN its
# cwd-relative imwrite("result.png") fails (permission denied), so rc alone
# is not a success signal. This launcher therefore:
#   * runs the vendor app with cwd in a fresh 0700 user-owned workspace
#     (${YOLO_OUT_DIR:-$HOME/yolov5-runs}/run-XXXXXXXX) — result.png lands
#     there, user-writable; NO chmod/chown of the vendor tree, no root-only
#     path, no global LD_PRELOAD (still per-process only);
#   * after vendor rc==0 with the documented >=2-argument inference form,
#     REQUIRES a nonempty regular result.png in the workspace; missing =>
#     misleading success rejected with rc=65 (no-arg help/error calls are
#     NOT subject to this check);
#   * removes the workspace on any nonzero outcome (vendor rc!=0, rc65)
#     unless YOLO_KEEP=1; rm -rf of the unique mode-0700 user-owned dir is
#     sufficient — NO recursive chmod (symlink targets are never touched,
#     rm removes the link only). Outputs inside are user-owned by
#     construction; the workspace path is printed to STDERR (locator).
#     A RELATIVE YOLO_OUT_DIR override is canonicalized (caller-cwd) to an
#     absolute BASE BEFORE mktemp/chdir, fail-closed; otherwise the post-cd
#     cleanup would resolve the relative RUN against the wrong cwd and leak.
#
# Pins unchanged: vendor exe AND OpenCV core/imgproc FULL SHA256 verified
# before every run; any mismatch => exit 1 (no launch). The in-.so ctor path
# check is a coarse guard only — the identity guarantee is THIS launcher's
# hash pin.
#
# Argument semantics (v1 compatible): v1 did `cd /opt/yolov5` FIRST, so its
# relative args (and relative SHIM_SO override) resolved against the VENDOR
# dir. That priority is PRESERVED: per arg — vendor-relative existing entry
# wins (documented collision rule); caller-cwd-existing fallback only when
# the vendor dir has no such entry; absolute paths pass through; anything
# else literally (flags, empty args). Relative SHIM_SO override is
# canonicalized BEFORE any cwd change, same priority order (vendor-relative
# first = v1 behavior, caller-cwd fallback documented); unresolved keeps the
# literal path and is clearly rejected by the -f existence check below.
# Static evidence for the relative-asset set (strings on pinned vendor exe,
# SHA 5cdd2677…): the ONLY bare relative filename is "result.png"; the
# %s.input_N/%s.output_N dump names derive from the (now absolutized) args
# and are not produced by the documented 2-arg CLI (no *.txt in the vendor
# dir after the verified root runs).
#
# Signal behavior makes no tested claim: the vendor app runs as a foreground
# child; interactive SIGINT/SIGTERM reach the foreground process group as
# usual. v1 used exec; v2.1 runs a child to enable output verification and
# cleanup.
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
# canonicalize relative SHIM_SO BEFORE any cwd change (vendor-relative = v1)
case "$SHIM_SO" in
  /*) ;;
  *)  if [ -e "$VENDOR_DIR/$SHIM_SO" ]; then SHIM_SO="$VENDOR_DIR/$SHIM_SO"
      elif [ -e "$SHIM_SO" ]; then SHIM_SO="$(realpath -e -- "$SHIM_SO")"
      fi ;;
esac
[ -f "$SHIM_SO" ] || { echo "missing $SHIM_SO"; exit 1; }
# absolutize args: vendor-relative priority (v1), caller-cwd fallback, literal
ARGS=()
for a in "$@"; do
  if [ -n "$a" ] && [ "${a:0:1}" != "/" ] && [ -e "$VENDOR_DIR/$a" ]; then
    ARGS+=("$VENDOR_DIR/$a")
  elif [ -n "$a" ] && [ -e "$a" ]; then
    ARGS+=("$(realpath -e -- "$a")")
  else
    ARGS+=("$a")
  fi
done
# per-run private workspace (0700, unique => concurrency-safe)
BASE="${YOLO_OUT_DIR:-${HOME:?HOME unset (set YOLO_OUT_DIR)}/yolov5-runs}"
# A caller-relative YOLO_OUT_DIR override is canonicalized to an ABSOLUTE path
# BEFORE mktemp/chdir (resolved against the caller cwd = documented override
# semantics); fail closed if canonicalization fails. Otherwise a relative BASE
# would make RUN relative too, and after `cd $RUN` the failure-cleanup
# `rm -rf $RUN` would resolve against the WRONG cwd and leak the real dir.
case "$BASE" in
  /*) ;;
  *)  RB=$(realpath -m -- "$BASE" 2>/dev/null) || RB=""
      [ -n "$RB" ] || { echo "yolo-launch: cannot canonicalize YOLO_OUT_DIR '$BASE'"; exit 1; }
      BASE="$RB" ;;
esac
mkdir -m 0700 -p -- "$BASE" || { echo "yolo-launch: cannot create $BASE"; exit 1; }
RUN=$(mktemp -d "$BASE/run-XXXXXXXX") || { echo "yolo-launch: mktemp under $BASE failed"; exit 1; }
echo "yolo-launch: workspace $RUN (result.png lands here)" >&2
cd -- "$RUN" || { echo "yolo-launch: cannot enter $RUN"; rm -rf -- "$RUN"; exit 1; }
LD_PRELOAD="$SHIM_SO" "$VENDOR_DIR/yolov5" "${ARGS[@]}"
rc=$?
# vendor rc0 is NOT proof of success (board: imwrite fail kept rc0): require
# the documented inference form (>=2 args) to leave a nonempty REGULAR
# result.png; a symlink is rejected (-L) since the contract claims a regular
# file owned by the workspace
if [ "$rc" -eq 0 ] && [ "$#" -ge 2 ]; then
  if [ ! -f result.png ] || [ -L result.png ] || [ ! -s result.png ]; then
    echo "yolo-launch: vendor rc=0 but result.png missing/empty/not-regular in $RUN — rejecting (rc65)" >&2
    rc=65
  fi
fi
if [ "$rc" -ne 0 ] && [ "${YOLO_KEEP:-0}" != "1" ]; then
  rm -rf -- "$RUN"
  echo "yolo-launch: outcome rc=$rc; workspace removed (set YOLO_KEEP=1 to keep)" >&2
elif [ "$rc" -ne 0 ]; then
  echo "yolo-launch: outcome rc=$rc; workspace kept" >&2
fi
exit "$rc"
