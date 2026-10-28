#!/bin/bash
# make-cvabi-shim-pkg.sh — reproducible private shim package (tar+installer).
# Input: compiled cvabi_wrap.so (from tracked cvabi-wrap.c, commit 3821dd2,
# built on Orin noble arm64: gcc -O2 -fPIC -shared -Wall -Wextra
# -Werror=implicit-function-declaration -ldl -lpthread). NO board run claimed.
set -euo pipefail
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-cvabi-shim-pkg}"
SHIM_SHA=edb9a65400ce9fc6d657bc9ef9880437eaae80c0460ea74952387ff81599b474
[ -f "$SRC_DIR/cvabi_wrap.so" ] || { echo "cvabi_wrap.so not in dir (copy from verified build)"; exit 1; }
echo "$SHIM_SHA  $SRC_DIR/cvabi_wrap.so" | sha256sum -c - >/dev/null || { echo "shim SHA mismatch"; exit 1; }
STAGE="$(mktemp -d)"; trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/$OUT"
cp "$SRC_DIR/cvabi_wrap.so" "$SRC_DIR/yolo-launch.sh" "$SRC_DIR/install-cvabi-shim.sh" "$SRC_DIR/cvabi-wrap.c" "$STAGE/$OUT/"
cat > "$STAGE/$OUT/README.txt" <<'RDOC'
Private CVABI shim package (NOT board-run yet; historical live tests 117/120/122
were earlier binaries). Install on board: sudo bash install-cvabi-shim.sh
(verify pins, unique backup, atomic install of OUR two files only).
Rollback: restore from backup dir printed by installer or delete
/opt/yolov5/{cvabi_wrap.so,yolo-launch.sh}. Run: /opt/yolov5/yolo-launch.sh <args>
RDOC
( cd "$STAGE" && find "$OUT" -type f -exec sha256sum {} \; | sort -k2 > "$OUT/SHA256SUMS" && tar -czf "$OUT.tar.gz" "$OUT" )
mv "$STAGE/$OUT.tar.gz" .
echo "built: $OUT.tar.gz"; sha256sum "$OUT.tar.gz"
