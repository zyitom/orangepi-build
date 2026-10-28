#!/bin/bash
# make-cvabi-shim-pkg.sh — reproducible private shim package (tar+installer).
# Input cvabi_wrap.so = the v4-generation binary built from tracked
# cvabi-wrap.c (source commit 36249fc3…), built on Orin noble arm64:
# gcc -O2 -fPIC -shared -Wall -Wextra
# -Werror=implicit-function-declaration -ldl -lpthread.  REUSE the verified
# binary — do NOT recompile.  Board acceptance: A/B/C all PASS (exec
# NPU-V4-CANDIDATE-RESULT / NPU-V4-NATIVE-RESULT): 13 deterministic runs on
# the old vendor app (correct labels, zero garbage rects), current-ABI distro
# client and exact-vendor 14-name raw byte-compare identical to the native
# reference on BOTH vendor input images (dog.jpg / dog_640_640.jpg).
# SHA256SUMS excludes itself (generated in a temp file, then moved in) and the
# final tar is re-extracted and `sha256sum -c`-verified before release.
set -euo pipefail
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-cvabi-shim-pkg-v5}"
SHIM_SHA=ce597494b08b82e2de7ea26633f386e055785f20effbc3c3dbb0f71c706e1780
[ -f "$SRC_DIR/cvabi_wrap.so" ] || { echo "cvabi_wrap.so not in dir (copy from verified build)"; exit 1; }
echo "$SHIM_SHA  $SRC_DIR/cvabi_wrap.so" | sha256sum -c - >/dev/null || { echo "shim SHA mismatch"; exit 1; }
STAGE="$(mktemp -d)"; VRF="$(mktemp -d)"
trap 'rm -rf "$STAGE" "$VRF"' EXIT
mkdir -p "$STAGE/$OUT"
cp "$SRC_DIR/cvabi_wrap.so" "$SRC_DIR/yolo-launch.sh" "$SRC_DIR/install-cvabi-shim.sh" "$SRC_DIR/cvabi-wrap.c" "$STAGE/$OUT/"
cat > "$STAGE/$OUT/README.txt" <<'RDOC'
Private CVABI shim package (v5 line).
cvabi_wrap.so is the v4-generation binary from tracked cvabi-wrap.c
(source 36249fc3..., SHA ce597494...): getTextSize x8-sret return fix
(asm entry trampoline) + putText packed-Point fix. This REPLACES the old
edb9a654... shim as the product pin (old binary and the v4 package tar stay
historical, not overwritten). Board acceptance: A/B/C all PASS — 13
deterministic runs on the old vendor app with correct labels and zero
garbage rects; current-ABI distro client and exact-vendor 14-name raw
byte-compare identical to the native reference on BOTH vendor input images
(deterministic hashes). A7Z has never been on the board. Each generated
package tar / launcher set is still acceptance-tracked by the external
report; a static generation here never asserts runtime success by itself.

Install on board:
  sudo bash install-cvabi-shim.sh
(verifies all pins incl. vendor exe + OpenCV full SHAs, unique backup, atomic
install of OUR two files only; isolated testing: CVABI_ROOT/CVABI_DEST).
Rollback: restore from the backup dir printed by the installer or delete
/opt/yolov5/{cvabi_wrap.so,yolo-launch.sh}. Run: /opt/yolov5/yolo-launch.sh <args>
RDOC
( cd "$STAGE" && find "$OUT" -type f -exec sha256sum {} \; | sort -k2 > "$STAGE/sums.tmp" && mv "$STAGE/sums.tmp" "$OUT/SHA256SUMS" )
( cd "$STAGE" && tar -czf "$OUT.tar.gz" "$OUT" )
# strict verification of the produced tar: extract elsewhere, list == expected 6 files, sums check
tar -xzf "$STAGE/$OUT.tar.gz" -C "$VRF"
expected="README.txt SHA256SUMS cvabi-wrap.c cvabi_wrap.so install-cvabi-shim.sh yolo-launch.sh"
actual="$(cd "$VRF/$OUT" && ls -A | LC_ALL=C sort | tr '\n' ' ' | sed 's/ $//')"
[ "$actual" = "$expected" ] || { echo "package content set mismatch: [$actual]"; exit 1; }
( cd "$VRF" && sha256sum -c "$OUT/SHA256SUMS" ) >/dev/null || { echo "SHA256SUMS verification failed"; exit 1; }
mv "$STAGE/$OUT.tar.gz" .
echo "built+verified: $OUT.tar.gz"; sha256sum "$OUT.tar.gz"
