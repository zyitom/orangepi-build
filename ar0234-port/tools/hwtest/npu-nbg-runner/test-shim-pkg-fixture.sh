#!/bin/bash
# test-shim-pkg-fixture.sh — HOST-ONLY fixture regression for the PRIVATE
# cvabi shim installer (install-cvabi-shim.sh) and packager
# (make-cvabi-shim-pkg.sh). Uses fake pin contents + temp sed copies (the
# tracked scripts keep their real pins); sandbox rootfs via CVABI_ROOT/
# CVABI_DEST. NO arm64 build, NO real mount, NO board — proves installer
# scope (two private files only), independent backup, pre-write pin
# verification (fail-closed), boundary gates, and the packager whitelist +
# self-verification. Not a runtime/NPU claim.
set -u
SRC="$(cd "$(dirname "$0")" && pwd)"
TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT
VSHA=$(printf 'fake-vendor-exe\n' | sha256sum | awk '{print $1}')
CSHA=$(printf 'fake-core\n'        | sha256sum | awk '{print $1}')
ISHA=$(printf 'fake-imgproc\n'     | sha256sum | awk '{print $1}')
printf 'fake-vendor-exe\n' > "$TMP/vendor"; printf 'fake-core\n' > "$TMP/core"
printf 'fake-imgproc\n' > "$TMP/imgproc"; printf 'fake-shim\n' > "$TMP/shim.so"
SSHA=$(sha256sum "$TMP/shim.so" | awk '{print $1}')
LNSHA=$(sha256sum "$SRC/yolo-launch.sh" | awk '{print $1}')
# patched installer copy (fixture pins, same logic/lines otherwise)
sed -e "s|^SHIM_SHA=.*|SHIM_SHA=$SSHA|" \
    -e "s|^VENDOR_SHA=.*|VENDOR_SHA=$VSHA|" \
    -e "s|^CORE_SHA=.*|CORE_SHA=$CSHA|" \
    -e "s|^IMGPROC_SHA=.*|IMGPROC_SHA=$ISHA|" \
    "$SRC/install-cvabi-shim.sh" > "$TMP/installer"; chmod +x "$TMP/installer"
cp "$TMP/shim.so" "$TMP/cvabi_wrap.so"; cp "$SRC/yolo-launch.sh" "$TMP/yolo-launch.sh"
pass=0; failn=0
ok(){ echo "PASS: $1"; pass=$((pass+1)); }
bad(){ echo "FAIL: $1"; failn=$((failn+1)); }
mksandbox(){ rm -rf "$1"; mkdir -p "$1/opt/yolov5" "$1/lib"
  cp "$TMP/vendor" "$1/opt/yolov5/yolov5"; cp "$TMP/core" "$1/lib/libopencv_core.so.4.5"
  cp "$TMP/imgproc" "$1/lib/libopencv_imgproc.so.4.5"
  printf 'OLD-LAUNCHER\n' > "$1/opt/yolov5/yolo-launch.sh"
  printf 'OLD-SHIM\n' > "$1/opt/yolov5/cvabi_wrap.so"; }
# T1 success: exactly two private files, backup dir, pins verified, no other change
R="$TMP/r1"; mksandbox "$R"
BEFORE=$(find "$R" -type f | sort | xargs sha256sum | sha256sum | awk '{print $1}')
for f in opt/yolov5/yolov5 lib/libopencv_core.so.4.5 lib/libopencv_imgproc.so.4.5; do
  sha256sum "$R/$f"; done > "$TMP/t1.vendor.before"
CVABI_ROOT="$R" CVABI_DEST=/opt/yolov5 "$TMP/installer" > "$TMP/t1.out" 2>&1; rc=$?
[ $rc -eq 0 ] && ok "T1 installer rc0" || bad "T1 rc=$rc: $(cat "$TMP/t1.out")"
grep -q "backup:" "$TMP/t1.out" && ok "T1 unique backup dir reported" || bad "T1 no backup line"
N=$(find "$R/opt/yolov5" -maxdepth 1 -type f | wc -l); BK=$(find "$R/opt/yolov5" -maxdepth 1 -type d -name 'cvabi-shim-backup-*' | wc -l)
[ "$N" -eq 3 ] && [ "$BK" -eq 1 ] && ok "T1 exactly yolov5+shim+launcher (3 files) + 1 backup dir" || bad "T1 file count N=$N BK=$BK"
cmp -s "$SRC/yolo-launch.sh" "$R/opt/yolov5/yolo-launch.sh" && cmp -s "$TMP/shim.so" "$R/opt/yolov5/cvabi_wrap.so" && ok "T1 installed contents exact" || bad "T1 contents differ"
[ -x "$R/opt/yolov5/yolo-launch.sh" ] && [ "$(stat -c %a "$R/opt/yolov5/cvabi_wrap.so")" = 755 ] && ok "T1 modes 0755" || bad "T1 modes"
BKF=$(find "$R/opt/yolov5" -path '*cvabi-shim-backup-*' -name cvabi_wrap.so | head -1); [ -n "$BKF" ] && [ "$(cat "$BKF")" = "OLD-SHIM" ] && ok "T1 backup preserved old shim" || bad "T1 backup content"
for f in opt/yolov5/yolov5 lib/libopencv_core.so.4.5 lib/libopencv_imgproc.so.4.5; do
  sha256sum "$R/$f"; done > "$TMP/t1.vendor.after"
cmp -s "$TMP/t1.vendor.before" "$TMP/t1.vendor.after" && ok "T1 vendor/core/imgproc full contents invariant" || bad "T1 vendor files changed"
# T2 pin mismatch BEFORE any write (vendor tampered) -> rc1, tree untouched
R="$TMP/r2"; mksandbox "$R"; printf 'TAMPERED\n' >> "$R/opt/yolov5/yolov5"
CVABI_ROOT="$R" CVABI_DEST=/opt/yolov5 "$TMP/installer" > "$TMP/t2.out" 2>&1; rc=$?
[ $rc -eq 1 ] && grep -q "PIN-FAIL" "$TMP/t2.out" \
  && [ "$(cat "$R/opt/yolov5/cvabi_wrap.so")" = "OLD-SHIM" ] \
  && [ "$(cat "$R/opt/yolov5/yolo-launch.sh")" = "OLD-LAUNCHER" ] \
  && [ -z "$(find "$R/opt/yolov5" -maxdepth 1 -type d -name 'cvabi-shim-backup-*')" ] \
  && ok "T2 vendor pin fail-closed rc1, zero writes (old private files intact, no backup)" || bad "T2 rc=$rc: $(cat "$TMP/t2.out")"
# T3 missing shim SOURCE file -> rc1 before any target write
R="$TMP/r3"; mksandbox "$R"; mv "$TMP/cvabi_wrap.so" "$TMP/cvabi_wrap.so.hold"
CVABI_ROOT="$R" CVABI_DEST=/opt/yolov5 "$TMP/installer" > "$TMP/t3.out" 2>&1; rc=$?
[ $rc -eq 1 ] && grep -q "missing cvabi_wrap.so\|PIN-FAIL" "$TMP/t3.out" \
  && [ "$(cat "$R/opt/yolov5/cvabi_wrap.so")" = "OLD-SHIM" ] \
  && ok "T3 missing source fail-closed, target untouched" || bad "T3 rc=$rc: $(cat "$TMP/t3.out")"
mv "$TMP/cvabi_wrap.so.hold" "$TMP/cvabi_wrap.so"
# T4 boundary gates: relative ROOT, ROOT=/ with non-default DEST, .. escape
R="$TMP/r4"; mksandbox "$R"
CVABI_ROOT="relative/path" CVABI_DEST=/opt/yolov5 "$TMP/installer" > "$TMP/t4.out" 2>&1; rc=$?
[ $rc -eq 1 ] && grep -q "absolute" "$TMP/t4.out" && ok "T4 relative ROOT refused" || bad "T4 rc=$rc"
CVABI_ROOT=/ CVABI_DEST=/elsewhere "$TMP/installer" > "$TMP/t4b.out" 2>&1; rc=$?
[ $rc -eq 1 ] && grep -q "refusing non-default DEST with root=/" "$TMP/t4b.out" && ok "T4 root=/ + non-default DEST refused" || bad "T4b rc=$rc: $(cat "$TMP/t4b.out")"
CVABI_ROOT="$R/../$R" CVABI_DEST=/opt/yolov5 "$TMP/installer" > "$TMP/t4c.out" 2>&1; rc=$?
[ $rc -eq 1 ] && ok "T4 '..' in ROOT refused" || bad "T4c rc=$rc"
# T5 REAL escape: DEST dir replaced by symlink to outside + external sentinel
R="$TMP/r5"; mksandbox "$R"; rm -rf "$R/opt/yolov5"
mkdir -p "$TMP/outside-opt"; printf 'SENTINEL\n' > "$TMP/outside-opt/sentinel"
ln -s "$TMP/outside-opt" "$R/opt/yolov5"
CVABI_ROOT="$R" CVABI_DEST=/opt/yolov5 "$TMP/installer" > "$TMP/t5.out" 2>&1; rc=$?
[ $rc -eq 1 ] && grep -q "escapes ROOT" "$TMP/t5.out" \
  && [ "$(cat "$TMP/outside-opt/sentinel")" = "SENTINEL" ] \
  && [ ! -e "$TMP/outside-opt/yolov5" ] \
  && ok "T5 escape symlink rejected rc1, external sentinel untouched" || bad "T5 rc=$rc: $(cat "$TMP/t5.out")"
# T6 packager: whitelist 6 members, self-verify, README v5 facts, deterministic
P="$TMP/pkg"; mkdir -p "$P"; cp "$TMP/shim.so" "$P/cvabi_wrap.so"; cp "$SRC/yolo-launch.sh" "$SRC/install-cvabi-shim.sh" "$SRC/cvabi-wrap.c" "$P/"
sed -e "s|^SHIM_SHA=.*|SHIM_SHA=$SSHA|" "$SRC/make-cvabi-shim-pkg.sh" > "$P/mkpkg"; chmod +x "$P/mkpkg"
(cd "$P" && ./mkpkg cvabi-shim-pkg-v5-test > mk.log 2>&1); rc=$?
[ $rc -eq 0 ] && ok "T6 packager rc0" || bad "T6 rc=$rc: $(tail -2 "$P/mk.log")"
tar -tzf "$P/cvabi-shim-pkg-v5-test.tar.gz" | sed 's|^[^/]*/||' | grep -v '^$' | LC_ALL=C sort | tr '\n' ' ' > "$TMP/members"
[ "$(cat "$TMP/members")" = "README.txt SHA256SUMS cvabi-wrap.c cvabi_wrap.so install-cvabi-shim.sh yolo-launch.sh " ] && ok "T6 member whitelist exact" || bad "T6 members: $(cat "$TMP/members")"
TARSHA1=$(sha256sum "$P/cvabi-shim-pkg-v5-test.tar.gz" | awk '{print $1}')
rm -rf "$TMP/x1"; mkdir "$TMP/x1"; tar -xzf "$P/cvabi-shim-pkg-v5-test.tar.gz" -C "$TMP/x1"
# perturb EVERYTHING the old tar used to leak: mtimes days apart + hostile umask
touch -d "2020-01-02 03:04:05 UTC" "$P"/*; touch -d "2019-12-31 23:59:59 UTC" "$P"/cvabi_wrap.so
rm -f "$P/cvabi-shim-pkg-v5-test.tar.gz"; (cd "$P" && umask 077 && ./mkpkg cvabi-shim-pkg-v5-test >> mk.log 2>&1)
TARSHA2=$(sha256sum "$P/cvabi-shim-pkg-v5-test.tar.gz" | awk '{print $1}')
[ "$TARSHA1" = "$TARSHA2" ] && ok "T6 tar byte-deterministic across mtimes/umask (metadata-normalized)" || bad "T6 nondeterministic ($TARSHA1 vs $TARSHA2)"
rm -rf "$TMP/x2"; mkdir "$TMP/x2"; tar -xzf "$P/cvabi-shim-pkg-v5-test.tar.gz" -C "$TMP/x2"
diff -r "$TMP/x1/cvabi-shim-pkg-v5-test" "$TMP/x2/cvabi-shim-pkg-v5-test" >/dev/null && ok "T6 member contents identical across generations" || bad "T6 member contents differ"
[ "$TARSHA1" != "$SSHA" ] && ok "T6 tar sha distinct from shim sha (not guessed here)" || bad "T6 tar==shim sha impossible"
grep -q "ce597\|getTextSize" "$P/pkgdir_readme" 2>/dev/null || true
rm -rf "$TMP/vx"; mkdir "$TMP/vx"; tar -xzf "$P/cvabi-shim-pkg-v5-test.tar.gz" -C "$TMP/vx"
grep -q "getTextSize x8-sret" "$TMP/vx/cvabi-shim-pkg-v5-test/README.txt" && grep -q "36249fc3" "$TMP/vx/cvabi-shim-pkg-v5-test/README.txt" && ok "T6 README describes v4 fixes + source" || bad "T6 README facts"
grep -q "SAME pinned binary" "$TMP/vx/cvabi-shim-pkg-v5-test/README.txt" && bad "T6 README still claims same-binary-as-edb" || ok "T6 README no stale same-binary claim"
# T7 packager refuses wrong shim bytes
printf 'wrong\n' > "$P/cvabi_wrap.so"; (cd "$P" && ./mkpkg wrong > mk2.log 2>&1); rc=$?
[ $rc -eq 1 ] && grep -q "shim SHA mismatch" "$P/mk2.log" && ok "T7 packager pin fail-closed" || bad "T7 rc=$rc"
echo "---- fixture summary: PASS=$pass FAIL=$failn ----"
[ $failn -eq 0 ]
