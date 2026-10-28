#!/bin/bash
# make-cvabi-shim-pkg.sh — reproducible private shim package (tar+installer).
# Input cvabi_wrap.so from tracked cvabi-wrap.c (commit 3821dd2), built on Orin
# noble arm64: gcc -O2 -fPIC -shared -Wall -Wextra
# -Werror=implicit-function-declaration -ldl -lpthread. NOT board-run.
# SHA256SUMS excludes itself (generated in a temp file, then moved in) and the
# final tar is re-extracted and `sha256sum -c`-verified before release.
set -euo pipefail
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-cvabi-shim-pkg}"
SHIM_SHA=edb9a65400ce9fc6d657bc9ef9880437eaae80c0460ea74952387ff81599b474
[ -f "$SRC_DIR/cvabi_wrap.so" ] || { echo "cvabi_wrap.so not in dir (copy from verified build)"; exit 1; }
echo "$SHIM_SHA  $SRC_DIR/cvabi_wrap.so" | sha256sum -c - >/dev/null || { echo "shim SHA mismatch"; exit 1; }
STAGE="$(mktemp -d)"; VRF="$(mktemp -d)"
trap 'rm -rf "$STAGE" "$VRF"' EXIT
mkdir -p "$STAGE/$OUT"
cp "$SRC_DIR/cvabi_wrap.so" "$SRC_DIR/yolo-launch.sh" "$SRC_DIR/install-cvabi-shim.sh" "$SRC_DIR/cvabi-wrap.c" "$STAGE/$OUT/"
cat > "$STAGE/$OUT/README.txt" <<'RDOC'
Private CVABI shim package.
cvabi_wrap.so is the SAME pinned binary (SHA edb9a654...) that already passed
live Zero board tests (RC0, evidence 117/120/122); this package REUSES that
verified binary unchanged — do NOT recompile it. What is NEW in each package
is the package set itself and the bundled yolo-launch.sh; NEITHER the new
package tar nor the new launcher has been board-run at generation time.
Acceptance of a generated package/launcher is tracked by the external
acceptance report (source-lane PATCH-REVIEW / lane state + exec-lane board
evidence) and must never be assumed from this static build.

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
