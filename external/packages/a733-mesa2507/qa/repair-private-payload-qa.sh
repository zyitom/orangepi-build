#!/bin/bash
# repair-private-payload-qa.sh — READ-ONLY offline QA for a mounted RC image.
# Complements (does NOT replace) the existing a733-final-acceptance suite on
# Orin (kernel/DTB/P1/branding checks stay there; run that first on the same
# ro mount). This script only verifies the PRIVATE payload additions:
#   A. a733-mesa2507 (private Mesa/zink) install + frozen identity + aliases
#   B. vendor Vulkan ICD + private ELF dependency closure (static, no GPU)
#   C. NPU yolov5/OpenCV/cvabi-shim pins (no NPU execution)
#   D. Zero3W: ar0234-camera 0.3.0 package + service/udev facts (A7Z: none)
# Verdict: OFFLINE-PASS / OFFLINE-FAIL; hardware-pending items are LISTED,
# never claimed (historical board PASS evidence 125/126 is NOT re-claimed).
#
# Usage (Orin builder, image already mounted READ-ONLY):
#   repair-private-payload-qa.sh --root /mnt/rcimg --board orangepizero3w \
#        [--admindir /mnt/rcimg/var/lib/dpkg]
# Safety: refuses ROOT=/ ; requires the mount to be ro via findmnt; performs
# ZERO writes to ROOT; never executes target binaries or Vulkan/EGL/GL.
set -uo pipefail   # NOT -e: we accumulate failures instead of aborting

usage() { echo "usage: $0 --root DIR --board orangepizero3w|cubiea7z [--admindir DIR]" >&2; exit 2; }

ROOT=""; BOARD=""; ADMINDIR=""
while [ $# -gt 0 ]; do
   case "$1" in
      --root) ROOT="${2:?}"; shift 2 ;;
      --board) BOARD="${2:?}"; shift 2 ;;
      --admindir) ADMINDIR="${2:?}"; shift 2 ;;
      *) usage ;;
   esac
done
[ -n "$ROOT" ] && [ -n "$BOARD" ] || usage
case "$BOARD" in orangepizero3w|cubiea7z) ;; *) echo "FAIL: unsupported BOARD '$BOARD'"; exit 2 ;; esac
[ "$ROOT" != "/" ] || { echo "FAIL: refusing ROOT=/"; exit 2; }
[ -d "$ROOT" ] || { echo "FAIL: ROOT not a directory: $ROOT"; exit 2; }

# read-only mount proof (findmnt is a required tool)
command -v findmnt >/dev/null 2>&1 || { echo "FAIL: findmnt not available"; exit 2; }
opts="$(findmnt -n -o OPTIONS --target "$ROOT" 2>/dev/null)" \
   || { echo "FAIL: findmnt cannot resolve mount for $ROOT"; exit 2; }
case ",$opts," in
   *,ro,*) : ;;
   *) echo "FAIL: $ROOT is not mounted read-only (options: $opts)"; exit 2 ;;
esac
echo "INFO: ROOT=$ROOT BOARD=$BOARD mount-options=ro ok"

ADMINDIR="${ADMINDIR:-$ROOT/var/lib/dpkg}"
[ -d "$ADMINDIR" ] || { echo "FAIL: dpkg admindir missing: $ADMINDIR"; exit 1; }
command -v dpkg-query >/dev/null 2>&1 || { echo "FAIL: dpkg-query not available"; exit 2; }
command -v readelf >/dev/null 2>&1 || { echo "FAIL: readelf not available"; exit 2; }

FAILS=0; HW=""
ok()  { echo "OK: $*"; }
bad() { echo "FAIL: $*"; FAILS=$((FAILS+1)); }
note(){ echo "WARN: $*"; }

pkg_installed() {  # pkg -> "install ok installed <ver>" or empty
   dpkg-query --admindir="$ADMINDIR" -W -f='${Status} ${Version}\n' "$1" 2>/dev/null
}

# ---------- A. private Mesa payload ----------
P="$ROOT/opt/a733-mesa2507"
LIB="lib/aarch64-linux-gnu"
st="$(pkg_installed a733-mesa2507)"
case "$st" in
   "install ok installed "*) ok "a733-mesa2507 installed: ${st#install ok installed }" ;;
   *) bad "a733-mesa2507 NOT installed (status: '$st')" ;;
esac
[ -x "$ROOT/usr/bin/a733-wayland-run" ] && ok "launcher present+executable" \
   || bad "launcher missing/not executable: /usr/bin/a733-wayland-run"
J="$P/share/glvnd/egl_vendor.d/50_mesa.json"
if [ -f "$J" ]; then
   grep -q "\"library_path\": \"/opt/a733-mesa2507/$LIB/libEGL_mesa.so.0.0.0\"" "$J" \
      && ok "EGL vendor JSON points at fixed prefix" \
      || bad "EGL vendor JSON library_path wrong (see $J)"
else bad "EGL vendor JSON missing: $J"; fi

# frozen R3 identity (FULL sha256, verbatim from the producer evidence table
# embedded in ../packager/make-a733-mesa2507-deb.sh FROZEN_R3 — do not guess)
declare -A FROZEN_R3=(
 ["$LIB/libEGL_mesa.so.0.0.0"]="597d937dd71970f4879e994ae266b3c7af12f10893d39ab9f17d8ad40cd42294"
 ["$LIB/libgallium-25.0.7.so"]="cd02e72387f4bd738c448a8ac59e2a2e95f1acab367e61c73d1a941c30c450ee"
 ["$LIB/libgbm.so.1.0.0"]="cafbd88517f48463286037af231b8af9b409d04666b146e99eaf71371e93c3cc"
 ["$LIB/dri/libdril_dri.so"]="778e5ed23a67f5a9597a2d1326eb9eff981b473761cb2c03a513a53ee258ce8d"
 ["$LIB/gbm/dri_gbm.so"]="5f9c890595ca808d0327f69b8bfb3c18aa4d0a46483d4b414e0da1935e50cc38"
 ["share/drirc.d/00-mesa-defaults.conf"]="47d92a9ea932d92a14e01d5936b24812112e207127749f0d92dd7ce0cf4e9132"
)
for rel in "${!FROZEN_R3[@]}"; do
   f="$P/$rel"
   if [ ! -f "$f" ]; then bad "frozen R3 file missing: /opt/a733-mesa2507/$rel"; continue; fi
   got="$(sha256sum "$f" | awk '{print $1}')"
   [ "$got" = "${FROZEN_R3[$rel]}" ] && ok "frozen R3 sha: $rel" \
      || bad "frozen R3 sha MISMATCH: $rel got=$got"
done
S="$P/SHA256SUMS"
if [ -f "$S" ]; then
   grep -q "SHA256SUMS" "$S" && bad "SHA256SUMS contains itself" \
      || ok "SHA256SUMS excludes itself"
   ( cd "$P" && sha256sum -c SHA256SUMS --quiet ) 2>/dev/null \
      && ok "SHA256SUMS self-check (relative to prefix)" \
      || bad "SHA256SUMS self-check FAILED"
else bad "SHA256SUMS missing at prefix"; fi

# aliases: exact versioned-soname targets; existence checked INSIDE the
# image by prefixing ROOT (never follow absolute symlinks to the host)
SYS="usr/lib/aarch64-linux-gnu"
declare -A ALIAS_MAP=(
 [libEGL.so]=libEGL.so.1 [libEGL.so.1]=libEGL.so.1
 [libGLESv2.so]=libGLESv2.so.2 [libGLESv2.so.2]=libGLESv2.so.2
 [libGLdispatch.so.0]=libGLdispatch.so.0
 [libOpenGL.so]=libOpenGL.so.0 [libOpenGL.so.0]=libOpenGL.so.0
)
for a in "${!ALIAS_MAP[@]}"; do
   l="$P/aliases/$a"; want="/$SYS/${ALIAS_MAP[$a]}"
   [ -L "$l" ] || { bad "alias missing: /opt/a733-mesa2507/aliases/$a"; continue; }
   t="$(readlink "$l")"
   [ "$t" = "$want" ] || bad "alias target wrong: $a -> $t (want $want)"
   [ -e "$ROOT/$SYS/${ALIAS_MAP[$a]}" ] || bad "alias target not present in image: $want"
   [ -L "$l" ] && [ "$t" = "$want" ] && [ -e "$ROOT/$SYS/${ALIAS_MAP[$a]}" ] \
      && ok "alias $a -> $want (target exists in image)"
done

# runtime dependency packages (incl. libvulkan1 per Orin owner Depends)
for pkg in libegl1 libgles2 libglvnd0 libopengl0 libvulkan1; do
   case "$(pkg_installed "$pkg")" in
      "install ok installed "*) ok "runtime dep installed: $pkg" ;;
      *) bad "runtime dep NOT installed: $pkg" ;;
   esac
done

# system Mesa untouched: private package file list confined to its prefixes
sysmesa="$(pkg_installed libegl-mesa0)"
case "$sysmesa" in
   "install ok installed 25.2.8"*) ok "system Mesa still installed: ${sysmesa#install ok installed }" ;;
   *) bad "system libegl-mesa0 unexpected state/version: '$sysmesa'" ;;
esac
while IFS= read -r f; do
   case "$f" in
      /opt/a733-mesa2507/*|/usr/bin/a733-wayland-run|/usr/share/doc/a733-mesa2507/*) ;;
      *) bad "private package owns out-of-scope path: $f" ;;
   esac
done < <(dpkg-query --admindir="$ADMINDIR" -L a733-mesa2507 2>/dev/null)
ok "private package path confinement checked"

# ---------- B. vendor ICD + static dependency closure ----------
ICD="$ROOT/usr/share/vulkan/icd.d/img_icd.json"
[ -f "$ICD" ] || bad "vendor ICD json missing: /usr/share/vulkan/icd.d/img_icd.json"
if [ -f "$ICD" ]; then
   lp="$(sed -n 's/.*"library_path"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$ICD" | head -n 1)"
   [ -n "$lp" ] || bad "cannot parse ICD library_path"
   case "$lp" in
      /*) t="$ROOT$lp" ;;
      */*) t="$ROOT/usr/share/vulkan/icd.d/$lp" ;;
      *)  t=""
          for d in "$ROOT/lib" "$ROOT/usr/lib" "$ROOT/usr/lib/aarch64-linux-gnu" "$ROOT/usr/local/lib"; do
             [ -e "$d/$lp" ] && t="$d/$lp" && break
          done ;;
   esac
   [ -n "$t" ] && [ -f "$t" ] && ok "ICD library resolves in image: $lp -> ${t#"$ROOT"}" \
      || bad "ICD library does not resolve inside image: $lp"
fi
# static closure: every NEEDED soname exists in image (bundle-internal or
# system dirs). Pure readelf — no GPU/Vulkan/EGL context is created.
declare -A SEEN
while IFS= read -r -d '' e; do
   while IFS= read -r s; do
      [ -n "${SEEN[$s]:-}" ] && continue; SEEN[$s]=1
      case " libgallium-25.0.7.so libgbm.so.1 libdril_dri.so dri_gbm.so libEGL_mesa.so.0 " in
         *" $s "*) ok "NEEDED internal: $s"; continue ;;
      esac
      found=0
      for d in "$P/$LIB" "$P/$LIB/dri" "$P/$LIB/gbm" \
               "$ROOT/$SYS" "$ROOT/lib" "$ROOT/usr/lib" "$ROOT/usr/local/lib"; do
         [ -e "$d/$s" ] && found=1 && break
      done
      [ "$found" -eq 1 ] && ok "NEEDED resolves in image: $s" \
         || bad "NEEDED unresolved in image: $s (from ${e#"$ROOT"})"
   done < <(readelf -d "$e" 2>/dev/null | sed -n 's/.*Shared library: \[\(.*\)\]$/\1/p')
done < <(find "$P" -type f -name '*.so*' -print0)

# ---------- C. NPU payload pins (no NPU execution) ----------
npupin() {  # relpath sha label
   f="$ROOT/$1"
   [ -f "$f" ] || { bad "NPU pin missing: $1"; return; }
   got="$(sha256sum "$f" | awk '{print $1}')"
   [ "$got" = "$2" ] && ok "NPU pin $3: $1" || bad "NPU pin MISMATCH $3: $1 got=$got"
}
npupin opt/yolov5/yolov5        5cdd267764dc351b0e28dd82e6e040934129967e5d192da813b2b155564ef2f1 yolov5
npupin lib/libopencv_core.so.4.5    89641cd004221797c3f02cc8fd8f31189de7fedfb518db2c2c99dc9d7ec8e375 opencv-core
npupin lib/libopencv_imgproc.so.4.5 686a8558599ca301bc669a2e3ffccfd50035cd3bacf0fe85b22d20d137adb7b6 opencv-imgproc
npupin opt/yolov5/cvabi_wrap.so     edb9a65400ce9fc6d657bc9ef9880437eaae80c0460ea74952387ff81599b474 cvabi-shim
YL="$ROOT/opt/yolov5/yolo-launch.sh"
if [ -f "$YL" ] && [ -x "$YL" ]; then
   yh="$(sha256sum "$YL" | awk '{print $1}')"
   ok "yolo-launch.sh present+executable (recorded sha $yh; no upstream pin — installer computes its own)"
else bad "yolo-launch.sh missing or not executable: /opt/yolov5/yolo-launch.sh"; fi

# ---------- D. camera (board-conditional) ----------
case "$BOARD" in
   orangepizero3w)
      cst="$(pkg_installed ar0234-camera)"
      case "$cst" in
         "install ok installed 0.3.0"*) ok "ar0234-camera 0.3.0 installed" ;;
         *) bad "ar0234-camera not installed@0.3.0 (status: '$cst')" ;;
      esac
      SVC="$ROOT/lib/systemd/system/ar0234-3ad.service"
      [ -f "$SVC" ] && ok "ar0234-3ad.service present" || bad "ar0234-3ad.service missing"
      if [ -f "$SVC" ]; then
         grep -q '^Condition' "$SVC" \
            && ok "service has presence Condition" \
            || note "ar0234-3ad.service has NO camera-presence Condition (Restart=on-failure); owner to decide guard — QA does not enable/modify anything"
      fi
      find "$ROOT/lib/udev/rules.d" "$ROOT/etc/udev/rules.d" -name '99-ar0234-camera.rules' -print -quit 2>/dev/null \
         | grep -q . && ok "udev rule 99-ar0234-camera.rules present" \
         || bad "udev rule 99-ar0234-camera.rules missing"
      HW="$HW camera-capture-on-hardware"
      ;;
   cubiea7z)
      echo "INFO: BOARD=cubiea7z — camera acceptance NOT claimed; ar0234-camera not required"
      HW="$HW (a7z: no-camera-claim)"
      ;;
esac

# ---------- verdict ----------
echo "HARDWARE-PENDING (NOT verified by this offline QA; not claimed):"
echo "  - hardware rendering via a733-wayland-run on this image (historical PASS evidence 125/126 = OLD image only)"
echo "  - NPU yolov5 run via yolo-launch.sh (detection quality needs goldens; not run here)"
for h in $HW; do echo "  - $h"; done
if [ "$FAILS" -eq 0 ]; then echo "OFFLINE-PASS"; exit 0; fi
echo "OFFLINE-FAIL ($FAILS failures)"; exit 1
