#!/bin/bash
# test-yolo-launch-fixture.sh — HOST-ONLY shell regression for yolo-launch.sh v2
# (per-run user-private workspace). This simulates ONLY the launcher's path /
# workspace / cleanup / pin behavior with a fake vendor dir on the build host.
# It makes NO NPU claim and does NOT touch /opt/yolov5 or any real board.
# The tracked launcher is never modified: the fixture seds VENDOR_DIR + the
# three pin SHAs + SHIM_SO default onto a TEMP COPY so the fake fixture files
# can pass the pin checks (production launcher keeps its hardcoded pins).
set -u
SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
LAUNCHER="$SRC_DIR/yolo-launch.sh"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
export YOLO_OUT_DIR="$TMP/out"   # keep host $HOME clean; base-dir logic itself is trivial
V="$TMP/vendor"; mkdir -p "$V/model" "$V/input_data"
printf 'core\n' > "$TMP/core.so";     CORE=$(sha256sum "$TMP/core.so" | awk '{print $1}')
printf 'imgproc\n' > "$TMP/imgproc.so"; IMGPROC=$(sha256sum "$TMP/imgproc.so" | awk '{print $1}')
printf 'shim\n' > "$V/cvabi_wrap.so"
printf 'model-bytes\n' > "$V/model/yolov5.nb"
printf 'jpg-bytes\n' > "$V/input_data/dog.jpg"
# fake vendor app: requires ALL args absolute; writes result.png in cwd;
# exits 3 when input basename is makefail.jpg (failure-cleanup scenario)
cat > "$V/yolov5" <<'EOF'
#!/bin/bash
for a in "$@"; do [ -n "$a" ] || continue; case "$a" in /*) ;; *) echo "NOT-ABSOLUTE: $a"; exit 9;; esac; done
for a in "$@"; do case "$a" in */makefail.jpg) echo "FAKE-FAIL"; exit 3;; esac; done
printf 'P6\n1 1\n255\n\0\0\0' > "$PWD/result.png" || exit 4
echo "fake-vendor-ok args:$*"
exit 0
EOF
chmod 0755 "$V/yolov5"
VSHA=$(sha256sum "$V/yolov5" | awk '{print $1}')
# patched launcher copy (fixture pins + fixture vendor dir + fixture shim)
L="$TMP/yolo-launch.sh"
sed -e "s|^VENDOR_DIR=.*|VENDOR_DIR=$V|" \
    -e "s|^VENDOR_SHA=.*|VENDOR_SHA=$VSHA|" \
    -e "s|^CORE_SHA=.*|CORE_SHA=$CORE|" \
    -e "s|^IMGPROC_SHA=.*|IMGPROC_SHA=$IMGPROC|" \
    -e "s|chk /lib/libopencv_core.so.4.5|chk $TMP/core.so|" \
    -e "s|chk /lib/libopencv_imgproc.so.4.5|chk $TMP/imgproc.so|" \
    -e "s|SHIM_SO=\"\${SHIM_SO:-\$VENDOR_DIR/cvabi_wrap.so}\"|SHIM_SO=\"$V/cvabi_wrap.so\"|" \
    "$LAUNCHER" > "$L"; chmod 0755 "$L"
pass=0; failn=0
ok(){ echo "PASS: $1"; pass=$((pass+1)); }
bad(){ echo "FAIL: $1"; failn=$((failn+1)); }
# T1 compat: v1-style relative args (resolve against vendor dir), cwd elsewhere
mkdir -p "$TMP/user1"; cd "$TMP/user1"
OUT=$("$L" model/yolov5.nb input_data/dog.jpg 2> "$TMP/t1.err"); rc=$?
[ $rc -eq 0 ] && [ "$OUT" = "fake-vendor-ok args:$V/model/yolov5.nb $V/input_data/dog.jpg" ] && ok "T1 relative-args absolutized rc0" || bad "T1 (rc=$rc out=$OUT)"
WS=$(sed -n 's/^yolo-launch: workspace \(.*\) (result.png lands here)$/\1/p' "$TMP/t1.err")
[ -n "$WS" ] && [ -f "$WS/result.png" ] && [ ! -e "$TMP/user1/result.png" ] && ok "T1 result.png in workspace, not in user cwd" || bad "T1 result.png location"
[ -d "$WS" ] && [ "$(stat -c %a "$WS")" = "700" ] && ok "T1 workspace 0700 private" || bad "T1 workspace perms ($(stat -c %a "$WS" 2>/dev/null))"
# T2 user's own local file wins over vendor-relative same name
printf 'vendor\n' > "$V/shadow.txt"; mkdir -p "$TMP/user2"; printf 'local\n' > "$TMP/user2/shadow.txt"; cd "$TMP/user2"
OUT=$("$L" shadow.txt 2>&1); rc=$?
echo "$OUT" | grep -q "args:$TMP/user2/shadow.txt" && ok "T2 cwd-existing arg wins" || bad "T2 ($OUT)"
# T3 unknown literal arg passes through
cd "$TMP/user2"
OUT=$("$L" --someflag 2>&1); rc=$?
echo "$OUT" | grep -q -- "--someflag" && ok "T3 literal arg untouched" || bad "T3 ($OUT)"
# T4 failure cleanup: fake app rc=3 => launcher rc=3, workspace removed
cd "$TMP/user2"
OUT=$("$L" "$V/input_data/makefail.jpg" 2> "$TMP/t4.err"); rc=$?
WS4=$(sed -n 's/^yolo-launch: workspace \(.*\) (result.png lands here)$/\1/p' "$TMP/t4.err")
[ $rc -eq 3 ] && [ -n "$WS4" ] && [ ! -d "$WS4" ] && ok "T4 failure rc propagated + workspace removed" || bad "T4 (rc=$rc ws=$WS4 exists=$(test -d "$WS4" && echo y || echo n))"
# T5 failure keep: YOLO_KEEP=1 keeps workspace
OUT=$(YOLO_KEEP=1 "$L" "$V/input_data/makefail.jpg" 2> "$TMP/t5.err"); rc=$?
WS5=$(sed -n 's/^yolo-launch: workspace \(.*\) (result.png lands here)$/\1/p' "$TMP/t5.err")
[ $rc -eq 3 ] && [ -d "$WS5" ] && ok "T5 YOLO_KEEP=1 keeps workspace on failure" || bad "T5 (rc=$rc kept=$(test -d "$WS5" && echo y || echo n))"
# T6 concurrency isolation: two parallel runs get distinct workspaces
cd "$TMP/user2"
"$L" model/yolov5.nb input_data/dog.jpg 2> "$TMP/p1.err" & P1=$!
"$L" model/yolov5.nb input_data/dog.jpg 2> "$TMP/p2.err" & P2=$!
wait $P1; r1=$?; wait $P2; r2=$?
W1=$(sed -n 's/^yolo-launch: workspace \(.*\) (result.png lands here)$/\1/p' "$TMP/p1.err")
W2=$(sed -n 's/^yolo-launch: workspace \(.*\) (result.png lands here)$/\1/p' "$TMP/p2.err")
[ $r1 -eq 0 ] && [ $r2 -eq 0 ] && [ -n "$W1" ] && [ -n "$W2" ] && [ "$W1" != "$W2" ] \
  && [ -f "$W1/result.png" ] && [ -f "$W2/result.png" ] \
  && ok "T6 parallel runs isolated (distinct workspaces, both rc0)" || bad "T6 (r1=$r1 r2=$r2 w1=$W1 w2=$W2)"
# T7 pin fail: corrupt vendor exe => rc1, no workspace created
printf 'tampered\n' > "$TMP/tamper"; cat "$TMP/tamper" >> "$V/yolov5.bak" 2>/dev/null
cp "$V/yolov5" "$V/yolov5.good"; printf 'X' >> "$V/yolov5"
cd "$TMP/user2"
OUT=$("$L" model/yolov5.nb 2>&1); rc=$?
[ $rc -eq 1 ] && echo "$OUT" | grep -q "PIN-FAIL" && ok "T7 pin mismatch fail-closed rc1" || bad "T7 (rc=$rc out=$OUT)"
cp "$V/yolov5.good" "$V/yolov5"
# T8 missing shim => rc1 before workspace
mv "$V/cvabi_wrap.so" "$V/cvabi_wrap.so.hold"
OUT=$("$L" model/yolov5.nb 2>&1); rc=$?
[ $rc -eq 1 ] && echo "$OUT" | grep -q "missing" && ok "T8 missing shim rc1 pre-launch" || bad "T8 (rc=$rc out=$OUT)"
mv "$V/cvabi_wrap.so.hold" "$V/cvabi_wrap.so"
# T9 absolute user args pass through unchanged
cd "$TMP/user2"
OUT=$("$L" "$V/model/yolov5.nb" 2>&1); rc=$?
echo "$OUT" | grep -q "args:$V/model/yolov5.nb" && ok "T9 absolute arg unchanged" || bad "T9 ($OUT)"
# T10 empty-string arg passed through (not mapped to vendor dir)
cd "$TMP/user2"
OUT=$("$L" "" model/yolov5.nb 2>&1); rc=$?
echo "$OUT" | grep -q "args: $V/model/yolov5.nb" && ok "T10 empty arg untouched" || bad "T10 ($OUT)"
echo "---- fixture summary: PASS=$pass FAIL=$failn ----"
[ $failn -eq 0 ]
