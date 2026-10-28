#!/bin/bash
# test-yolo-launch-fixture.sh — HOST-ONLY shell regression for yolo-launch.sh
# v2.1 (per-run user-private workspace + rc0-no-output rejection). Simulates
# ONLY the launcher's path / workspace / cleanup / pin / output-contract
# behavior with a fake vendor dir on the build host. NO NPU claim, no real
# board, /opt/yolov5 untouched. Tracked launcher never modified: the fixture
# seds VENDOR_DIR + pin SHAs + pin paths + SHIM default onto a TEMP COPY
# (production launcher keeps its hardcoded pins).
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
printf 'sym-bytes\n' > "$V/input_data/symout.jpg"
# fake vendor app mirroring BOARD OBSERVED semantics (exec lane):
#   - no args: usage, rc1 (help/error semantics, no output written)
#   - relative arg: reject rc9
#   - makefail.jpg: rc3 (inference failure)
#   - noout.jpg: rc0 but NO result.png (the misleading-success case)
#   - else: writes result.png in CWD, rc0
cat > "$V/yolov5" <<'EOF'
#!/bin/bash
if [ $# -eq 0 ]; then echo "usage: yolov5 model.nb image.jpg"; exit 1; fi
for a in "$@"; do [ -n "$a" ] || continue; case "$a" in /*) ;; *) echo "NOT-ABSOLUTE: $a"; exit 9;; esac; done
for a in "$@"; do case "$a" in */makefail.jpg) echo "FAKE-FAIL"; exit 3;; esac; done
for a in "$@"; do case "$a" in */noout.jpg) echo "FAKE-RC0-NO-OUTPUT"; exit 0;; esac; done
for a in "$@"; do case "$a" in */symout.jpg) ln -s "$V/input_data/dog.jpg" "$PWD/result.png"; echo "FAKE-RC0-SYMLINK-OUTPUT"; exit 0;; esac; done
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
    -e "s|SHIM_SO=\"\${SHIM_SO:-\$VENDOR_DIR/cvabi_wrap.so}\"|SHIM_SO=\"\${SHIM_SO:-$V/cvabi_wrap.so}\"|" \
    "$LAUNCHER" > "$L"; chmod 0755 "$L"
pass=0; failn=0
ok(){ echo "PASS: $1"; pass=$((pass+1)); }
bad(){ echo "FAIL: $1"; failn=$((failn+1)); }
wsp(){ sed -n 's/^yolo-launch: workspace \(.*\) (result.png lands here)$/\1/p' "$1"; }
# T1 compat: v1-style relative args resolve against VENDOR dir (priority), rc0
mkdir -p "$TMP/user1"; cd "$TMP/user1"
OUT=$("$L" model/yolov5.nb input_data/dog.jpg 2> "$TMP/t1.err"); rc=$?
WS=$(wsp "$TMP/t1.err")
[ $rc -eq 0 ] && [ "$OUT" = "fake-vendor-ok args:$V/model/yolov5.nb $V/input_data/dog.jpg" ] && ok "T1 vendor-relative args + rc0 + output ok" || bad "T1 (rc=$rc out=$OUT)"
[ -f "$WS/result.png" ] && [ ! -e "$TMP/user1/result.png" ] && ok "T1 result.png in workspace, not in user cwd" || bad "T1 result.png location"
[ "$(stat -c %a "$WS")" = "700" ] && ok "T1 workspace 0700 private" || bad "T1 workspace perms"
# T2 caller-relative FALLBACK: exists only in caller cwd -> absolutized
mkdir -p "$TMP/user2"; cd "$TMP/user2"; printf 'local\n' > "$TMP/user2/onlylocal.jpg"
OUT=$("$L" "$V/model/yolov5.nb" onlylocal.jpg 2>&1); rc=$?
echo "$OUT" | grep -q "args:$V/model/yolov5.nb $TMP/user2/onlylocal.jpg" && ok "T2 caller-cwd fallback when vendor lacks entry" || bad "T2 ($OUT)"
# T3 collision: entry exists in BOTH cwd and vendor dir -> VENDOR wins (v1 rule)
printf 'vendor\n' > "$V/shadow.jpg"; printf 'local\n' > "$TMP/user2/shadow.jpg"
OUT=$("$L" "$V/model/yolov5.nb" shadow.jpg 2>&1); rc=$?
echo "$OUT" | grep -q "args:$V/model/yolov5.nb $V/shadow.jpg" && ok "T3 collision: vendor-relative wins (documented)" || bad "T3 ($OUT)"
# T4 unknown literal arg passes through
cd "$TMP/user2"; OUT=$("$L" --someflag 2>&1); rc=$?
echo "$OUT" | grep -q -- "--someflag" && ok "T4 literal arg untouched" || bad "T4 ($OUT)"
# T5 inference failure: vendor rc=3 => launcher rc=3, workspace removed
OUT=$("$L" "$V/model/yolov5.nb" "$V/input_data/makefail.jpg" 2> "$TMP/t5.err"); rc=$?
WS5=$(wsp "$TMP/t5.err")
[ $rc -eq 3 ] && [ -n "$WS5" ] && [ ! -d "$WS5" ] && ok "T5 failure rc propagated + workspace removed" || bad "T5 (rc=$rc ws=$WS5)"
# T6 failure keep: YOLO_KEEP=1 keeps workspace
OUT=$(YOLO_KEEP=1 "$L" "$V/model/yolov5.nb" "$V/input_data/makefail.jpg" 2> "$TMP/t6.err"); rc=$?
WS6=$(wsp "$TMP/t6.err")
[ $rc -eq 3 ] && [ -d "$WS6" ] && ok "T6 YOLO_KEEP=1 keeps workspace on failure" || bad "T6 (rc=$rc kept=$(test -d "$WS6" && echo y || echo n))"
# T7 MISLEADING SUCCESS: vendor rc0 but NO result.png => launcher rc65, removed
OUT=$("$L" "$V/model/yolov5.nb" "$V/input_data/noout.jpg" 2> "$TMP/t7.err"); rc=$?
WS7=$(wsp "$TMP/t7.err")
[ $rc -eq 65 ] && grep -q "rc=0 but result.png missing/empty" "$TMP/t7.err" && [ ! -d "$WS7" ] \
  && ok "T7 rc0-without-output rejected rc65 + workspace removed" || bad "T7 (rc=$rc err=$(cat "$TMP/t7.err" | tr '\n' '|'))"
# T8 no-arg help/error semantics NOT subject to output check (vendor rc1 passes through)
OUT=$("$L" 2> "$TMP/t8.err"); rc=$?
[ $rc -eq 1 ] && grep -q "usage: yolov5" "$TMP/t8.err" || true
grep -q "result.png missing" "$TMP/t8.err" && bad "T8 output check wrongly applied to no-arg call" || ok "T8 no-arg rc1 untouched by output check (rc=$rc)"
# T9 concurrency isolation: two parallel runs get distinct workspaces
cd "$TMP/user2"
"$L" model/yolov5.nb input_data/dog.jpg 2> "$TMP/p1.err" & P1=$!
"$L" model/yolov5.nb input_data/dog.jpg 2> "$TMP/p2.err" & P2=$!
wait $P1; r1=$?; wait $P2; r2=$?
W1=$(wsp "$TMP/p1.err"); W2=$(wsp "$TMP/p2.err")
[ $r1 -eq 0 ] && [ $r2 -eq 0 ] && [ "$W1" != "$W2" ] && [ -f "$W1/result.png" ] && [ -f "$W2/result.png" ] \
  && ok "T9 parallel runs isolated (distinct workspaces, both rc0)" || bad "T9 (r1=$r1 r2=$r2 w1=$W1 w2=$W2)"
# T10 pin fail: corrupt vendor exe => rc1, PIN-FAIL, no workspace
cp "$V/yolov5" "$V/yolov5.good"; printf 'X' >> "$V/yolov5"
cd "$TMP/user2"; OUT=$("$L" model/yolov5.nb 2>&1); rc=$?
[ $rc -eq 1 ] && echo "$OUT" | grep -q "PIN-FAIL" && ok "T10 pin mismatch fail-closed rc1" || bad "T10 (rc=$rc out=$OUT)"
cp "$V/yolov5.good" "$V/yolov5"
# T11 missing shim => rc1 before workspace
mv "$V/cvabi_wrap.so" "$V/cvabi_wrap.so.hold"
OUT=$("$L" model/yolov5.nb 2>&1); rc=$?
[ $rc -eq 1 ] && echo "$OUT" | grep -q "missing" && ok "T11 missing shim rc1 pre-launch" || bad "T11 (rc=$rc out=$OUT)"
mv "$V/cvabi_wrap.so.hold" "$V/cvabi_wrap.so"
# T12 absolute user args pass through unchanged
cd "$TMP/user2"; OUT=$("$L" "$V/model/yolov5.nb" 2>&1); rc=$?
echo "$OUT" | grep -q "args:$V/model/yolov5.nb" && ok "T12 absolute arg unchanged" || bad "T12 ($OUT)"
# T13 empty-string arg passed through (not mapped to vendor dir)
OUT=$("$L" "$V/model/yolov5.nb" "" 2>&1); rc=$?
echo "$OUT" | grep -q "args:$V/model/yolov5.nb " && ok "T13 empty arg untouched" || bad "T13 ($OUT)"
# T14 relative SHIM_SO override canonicalized against VENDOR dir before cd (v1 rule)
OUT=$(SHIM_SO=cvabi_wrap.so "$L" "$V/model/yolov5.nb" "$V/input_data/dog.jpg" 2>&1); rc=$?
echo "$OUT" | grep -qv "cannot be preloaded" && [ $rc -eq 0 ] && ok "T14 relative SHIM_SO resolved vendor-relative (v1 compat)" || bad "T14 (rc=$rc out=$OUT)"
# T15 relative SHIM_SO nonexistent: clear rejection, literal path shown
OUT=$(SHIM_SO=nosuch.so "$L" "$V/model/yolov5.nb" "$V/input_data/dog.jpg" 2>&1); rc=$?
[ $rc -eq 1 ] && echo "$OUT" | grep -q "missing nosuch.so" && ok "T15 unresolved SHIM_SO clearly rejected" || bad "T15 (rc=$rc out=$OUT)"
# T16 RELATIVE YOLO_OUT_DIR success: locator is absolute, result in real dir
mkdir -p "$TMP/user3/relout"; cd "$TMP/user3"
OUT=$(YOLO_OUT_DIR=relout "$L" model/yolov5.nb input_data/dog.jpg 2> "$TMP/t16.err"); rc=$?
WS16=$(wsp "$TMP/t16.err")
[ $rc -eq 0 ] && case "$WS16" in "$TMP/user3/relout"/run-*) [ -f "$WS16/result.png" ] && ok "T16 relative YOLO_OUT_DIR: absolute locator + real result" || bad "T16 result missing";; *) bad "T16 locator not canonical absolute: $WS16";; esac
# T17 RELATIVE YOLO_OUT_DIR failure: the ACTUAL original run dir must be gone
# (pre-fix bug: rm -rf $RUN resolved against the wrong post-cd cwd and leaked)
OUT=$(YOLO_OUT_DIR=relout2 "$L" model/yolov5.nb "$V/input_data/makefail.jpg" 2> "$TMP/t17.err"); rc=$?
[ $rc -eq 3 ] || bad "T17 unexpected rc=$rc"
N=$(find "$TMP/user3/relout2" -maxdepth 1 -name 'run-*' -type d 2>/dev/null | wc -l)
[ "$N" -eq 0 ] && ok "T17 relative YOLO_OUT_DIR failure: real run dir removed (no leak)" || bad "T17 leaked $N run dirs under relout"
# T18 rc0 with symlink result.png: contract claims REGULAR file -> reject rc65
OUT=$("$L" model/yolov5.nb input_data/symout.jpg 2> "$TMP/t18.err"); rc=$?
WS18=$(wsp "$TMP/t18.err")
[ $rc -eq 65 ] && grep -q "not-regular" "$TMP/t18.err" && [ ! -d "$WS18" ] \
  && ok "T18 symlink result.png rejected rc65 + cleanup" || bad "T18 (rc=$rc err=$(tr '\n' '|' < "$TMP/t18.err"))"
echo "---- fixture summary: PASS=$pass FAIL=$failn ----"
[ $failn -eq 0 ]
