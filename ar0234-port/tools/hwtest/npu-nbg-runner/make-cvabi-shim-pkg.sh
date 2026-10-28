#!/bin/bash
# make-cvabi-shim-pkg.sh — reproducible private shim package (tar+installer).
# Input cvabi_wrap.so = the v4-generation binary built from tracked
# cvabi-wrap.c (source SHA 36249fc3…), compiled on Orin in the OLD
# orangepi:latest container (Ubuntu 22.04, gcc 11.4 / glibc 2.35):
# gcc -O2 -fPIC -shared -Wall -Wextra
# -Werror=implicit-function-declaration -ldl -lpthread.  REUSE the verified
# binary — do NOT recompile.  Board acceptance: A/B/C all PASS (exec
# NPU-V4-CANDIDATE-RESULT / NPU-V4-NATIVE-RESULT): 13 deterministic runs on
# the old vendor app (correct labels, zero garbage rects); the native
# reference / 14-name raw cmp is the harness SYNTHETIC Mat + three exact
# labels against the distro/vendor library; the two dog inputs are the
# B-stage 10+3 REAL vendor inferences with full output hashes
# 64d7acd8727d082583518072137e1cfb1bd6f4b5d699ac39e332bfe65a8a948a (dog.jpg)
# / 4148e35804c045f0957f46ff662dab952392d88285cb734b6e0539e14af293bb
# (dog_640_640.jpg) — separate evidence lines, not the same oracle.
# SHA256SUMS excludes itself (generated in a temp file, then moved in) and the
# final tar is re-extracted and `sha256sum -c`-verified before release.
# Reproducible archive: members sorted, fixed mtime/owner/group
# (--numeric-owner), normalized stage modes, gzip -n.  SOURCE_DATE_EPOCH
# (default 0, must be a non-negative integer) is ARCHIVE METADATA ONLY — it
# is not a build-time claim and says nothing about when the binary was made.
set -euo pipefail
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="${1:-cvabi-shim-pkg-v5}"
case "$OUT" in ""|.*|*/*) echo "OUT must be a controlled basename (no path, no leading dot)"; exit 1;; esac
EPOCH="${SOURCE_DATE_EPOCH:-0}"
case "$EPOCH" in ''|*[!0-9]*) echo "SOURCE_DATE_EPOCH must be a non-negative integer"; exit 1;; esac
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
(source SHA 36249fc3..., SHA ce597494...; compiled in the old orangepi:latest
container, Ubuntu 22.04 / gcc 11.4 / glibc 2.35): getTextSize x8-sret return
fix (asm entry trampoline) + putText packed-Point fix. This REPLACES the old
edb9a654... shim as the product pin (old binary and the historical v3 package
tar stay as records, not overwritten). Board acceptance: A/B/C all PASS —
(a) 13 deterministic runs on the old vendor app with correct labels and zero
garbage rects; (b) native-reference comparison = harness SYNTHETIC Mat +
three exact labels against the distro/vendor library, 14-name raw cmp
shim == native; (c) the two dog input images are the B-stage 10+3 REAL
vendor inferences with full output hashes
64d7acd8727d082583518072137e1cfb1bd6f4b5d699ac39e332bfe65a8a948a (dog.jpg) /
4148e35804c045f0957f46ff662dab952392d88285cb734b6e0539e14af293bb
(dog_640_640.jpg). A7Z has never been on the board. Each generated package
tar / launcher set is still acceptance-tracked by the external report; a
static generation here never asserts runtime success by itself.

Install on board:
  sudo bash install-cvabi-shim.sh
(verifies all pins incl. vendor exe + OpenCV full SHAs, unique backup, atomic
install of OUR two files only; isolated testing: CVABI_ROOT/CVABI_DEST).
Rollback: restore from the backup dir printed by the installer or delete
/opt/yolov5/{cvabi_wrap.so,yolo-launch.sh}. Run: /opt/yolov5/yolo-launch.sh <args>
RDOC
( cd "$STAGE" && find "$OUT" -type f -exec sha256sum {} \; | sort -k2 > "$STAGE/sums.tmp" && mv "$STAGE/sums.tmp" "$OUT/SHA256SUMS" )
# normalize archive metadata for reproducibility (metadata only, not a
# build-time claim): fixed modes/mtimes/owner/group, sorted members, gzip -n
find "$STAGE/$OUT" -type d -exec chmod 0755 {} +
find "$STAGE/$OUT" -type f -exec chmod 0644 {} +
find "$STAGE/$OUT" -exec touch --no-dereference --date="@$EPOCH" {} +
( cd "$STAGE" && tar --sort=name --mtime="@$EPOCH" --owner=0 --group=0 \
    --numeric-owner --format=gnu -cf - "$OUT" | gzip -n -9 > "$OUT.tar.gz" )
# strict verification of the produced tar: extract elsewhere, list == expected 6 files, sums check
tar -xzf "$STAGE/$OUT.tar.gz" -C "$VRF"
expected="README.txt SHA256SUMS cvabi-wrap.c cvabi_wrap.so install-cvabi-shim.sh yolo-launch.sh"
actual="$(cd "$VRF/$OUT" && ls -A | LC_ALL=C sort | tr '\n' ' ' | sed 's/ $//')"
[ "$actual" = "$expected" ] || { echo "package content set mismatch: [$actual]"; exit 1; }
( cd "$VRF" && sha256sum -c "$OUT/SHA256SUMS" ) >/dev/null || { echo "SHA256SUMS verification failed"; exit 1; }
mv "$STAGE/$OUT.tar.gz" .
echo "built+verified: $OUT.tar.gz"; sha256sum "$OUT.tar.gz"
