#!/usr/bin/env bash
# Regression test for compile_kernel error propagation in scripts/compilation.sh.
#
# Extracts the REAL kernel-build / GPU / packaging blocks from the live
# compilation.sh at run time (so the test tracks the script, not a copy) and
# runs them against a fake make + fake tee in a sandbox.
#
# Covered failure modes (all pure software process semantics - none of these
# results may be read as a hardware/CE pass):
#   1. make fails, tee succeeds, an OLD Image exists -> must error, not
#      present the stale Image as success (the bug: PIPESTATUS read outside
#      eval only sees tee's status)
#   2. normal success -> proceeds, .deb reaches DEB_STORAGE
#   3. packaging make fails while an OLD .deb exists -> must error BEFORE the
#      rsync moves the stale .deb into DEB_STORAGE
#   4. log-pipe member (tee) fails -> must error
#   5. GPU modules make fails -> must error
#   6. GPU modules build succeeds -> proceeds
#   7/8. eval fails before publishing statuses -> fail despite old artifacts
#
# Usage: scripts/test-compile-kernel-errorprop.sh [path/to/compilation.sh]

set -u

SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SCRIPT_UNDER_TEST="${1:-$SELF_DIR/compilation.sh}"

FAILURES=0

say()  { echo "[errorprop-test] $*"; }
fail() { echo "[errorprop-test] FAIL: $*" >&2; FAILURES=$((FAILURES + 1)); }
die()  { echo "[errorprop-test] FATAL: $*" >&2; exit 1; }

[[ -f $SCRIPT_UNDER_TEST ]] || die "script not found: $SCRIPT_UNDER_TEST"
bash -n "$SCRIPT_UNDER_TEST" || die "syntax error in $SCRIPT_UNDER_TEST"

# ---------------------------------------------------------------------------
# extract the real blocks from the script under test
# ---------------------------------------------------------------------------
WORK="$(mktemp -d)"
if [[ ${KEEP_WORK:-0} == 1 ]]; then
	echo "[errorprop-test] KEEP_WORK: $WORK"
else
	trap 'rm -rf "$WORK"' EXIT
fi

# kernel build block: from the "== kernel ==" log marker through the check
# that raises "Kernel was not built" (plus the closing fi)
sed -n '/== kernel ==/,/Kernel was not built/p' "$SCRIPT_UNDER_TEST" > "$WORK/block_kernel.sh"
echo "fi" >> "$WORK/block_kernel.sh"

# GPU block: the sun60iw2 conditional through its modules_install make
# (stop at the end of the modules_install invocation, including a possible
# `|| exit_with_error ...` continuation line)
awk '$0 ~ /LINUXFAMILY =~ sun60iw2/ {f=1} f {print} f && (($0 ~ /modules_install LICHEE/ && $0 !~ /\\$/) || $0 ~ /GPU modules install failed/) {exit}' \
	"$SCRIPT_UNDER_TEST" > "$WORK/block_gpu.sh"
echo "fi" >> "$WORK/block_gpu.sh"

# packaging block: from the deb-package log marker through the rsync that
# moves .debs into DEB_STORAGE (inclusive of the `cd ..` it needs)
awk '$0 ~ /deb packages: image, headers/ {f=1} f {print} f && $0 ~ /remove-source-files/ {exit}' \
	"$SCRIPT_UNDER_TEST" > "$WORK/block_pack.sh"

grep -q 'make' "$WORK/block_kernel.sh" && grep -q 'make' "$WORK/block_pack.sh" \
	|| die "extraction failed - anchors out of date?"

# stubs shared by every case
cat > "$WORK/stubs.sh" << 'EOF'
ERRLOG=""; # set per case
EVAL_CALLS=0
eval() {
 EVAL_CALLS=$((EVAL_CALLS + 1))
 if [[ $EVAL_CALLS == ${TEST_FAIL_EVAL_CALL:-0} ]]; then return 2; fi
 builtin eval "$@"
}
exit_with_error() { echo "TEST_EXIT_WITH_ERROR: $*" >> "$ERRLOG"; exit 99; }
display_alert() { :; }
grab_version() { echo "6.6.98"; }
improved_git() { echo "0000000000000000000000000000000000000000"; }
advanced_patch() { :; }
apply_patch_series() { :; }
userpatch_create() { :; }
find_toolchain() { echo ""; }
dpkg-architecture() { return 1; }
dpkg() { echo "amd64"; }
call_extension_method() { :; }
create_linux_source_package() { :; }
linux-version() { return 0; }
EOF

# fake make: classifies by arguments like the real invocations do
mkdir -p "$WORK/bin"
cat > "$WORK/bin/make" << 'EOF'
#!/usr/bin/env bash
if [[ $* == *modules_install* ]]; then
	exit "${TEST_GPU_INSTALL_RC:-${TEST_GPU_RC:-0}}"
fi
if [[ $* == *LICHEE_KERN_DIR* ]]; then
	exit "${TEST_GPU_RC:-0}"
fi
if [[ $* == *bindeb-pkg* || $* == *deb-pkg* ]]; then
	# a successful packaging run drops a fresh .deb next to the source tree
	if [[ ${TEST_PACK_RC:-0} == 0 ]]; then
		touch "$PWD/../linux-image-6.6.98-S1-A7ZTEST.deb"
	fi
	exit "${TEST_PACK_RC:-0}"
fi
# kernel build
if [[ ${TEST_KERNEL_RC:-0} == 0 ]]; then
	mkdir -p arch/arm64/boot
	touch "arch/arm64/boot/${KERNEL_IMAGE_TYPE:-Image}"
fi
echo "fake kernel make output"
exit "${TEST_KERNEL_RC:-0}"
EOF
chmod +x "$WORK/bin/make"

# fake tee that can be told to fail like a full log disk / broken pipe would
cat > "$WORK/bin/tee" << 'EOF'
#!/usr/bin/env bash
if [[ $1 == -a ]]; then cat >> "$2"; else cat > "$2"; fi
exit "${TEST_TEE_RC:-0}"
EOF
chmod +x "$WORK/bin/tee"

# build a runnable harness for one case
# $1..: extra env assignments (VAR=value) applied inside the harness
run_case() {
	local case_name="$1"; shift
	local linuxfamily="$1"; shift
	local harness="$WORK/harness_${case_name}.sh"

	{
		echo 'set -u'
		cat "$WORK/stubs.sh"
		for kv in "$@"; do printf 'export %s\n' "$kv"; done
		cat << EOF
PATH="$WORK/bin:\$PATH"
export PATH
ERRLOG="$WORK/err_${case_name}.txt"
DEST="$WORK/dest"; LOG_SUBPATH="log"; DEB_STORAGE="$WORK/debs"
SRC="$WORK"; EXTER="$WORK/exter"; USERPATCHES_PATH="$WORK/userpatches"
LINUXSOURCEDIR="$WORK/kernel-src"
ARCH="arm64"; ARCHITECTURE="arm64"; BOARDFAMILY="testfam"; BRANCH="current"
LINUXFAMILY="$linuxfamily"; LINUXCONFIG="testconfig"; KERNELPATCHDIR="test"
KERNEL_COMPILER=""; KERNEL_USE_GCC=""; CTHREADS="-j4"
CCACHE=""; SRC_LOADADDR=""; DEB_COMPRESS="xz"
MAINTAINER="Test"; MAINTAINERMAIL="test@example.org"
# set above the extracted region of the real compile_kernel()
kernel_packing="bindeb-pkg"; kerneldir="\$LINUXSOURCEDIR"
cd "\$LINUXSOURCEDIR" || exit 1
KERNEL_IMAGE_TYPE="Image"; KERNEL_EXTRA_TARGETS="modules dtbs"
KERNEL_CONFIGURE="no"; BUILD_KSRC="no"; CLEAN_LEVEL=""; USE_OVERLAYFS="no"
CREATE_PATCHES="no"; KERNEL_KEEP_CONFIG="no"; PROGRESS_LOG_TO_FILE="yes"
REVISION="S1-A7ZTEST"
mkdir -p "\$DEST/\$LOG_SUBPATH" "\$DEB_STORAGE" "\$EXTER/config/kernel" \
	"\$EXTER/patch/misc" "\$USERPATCHES_PATH" "\$LINUXSOURCEDIR/bsp/modules/gpu"
echo "CONFIG_TEST=y" > "\$EXTER/config/kernel/\$LINUXCONFIG.config"
: > "\$EXTER/patch/misc/headers-debian-byteshift.patch"
EOF
		echo 'compile_kernel_under_test() {'
		# variable the extracted blocks reference but set above the extracted
		# region of the real compile_kernel()
		echo '	toolchain=""'
		cat "$WORK/block_kernel.sh"
		cat "$WORK/block_gpu.sh"
		cat "$WORK/block_pack.sh"
		echo '}'
		echo 'compile_kernel_under_test'
		echo 'echo "HARNESS_COMPLETED_RC0"'
	} > "$harness"

	bash "$harness" > "$WORK/out_${case_name}.txt" 2>&1
	echo $?
}

assert_err() { # $1 full case name, $2 expected substring in error log
	grep -qF "$2" "$WORK/err_$1.txt" || fail "case $1: expected '$2' in error log; got: $(cat "$WORK/err_$1.txt" 2>/dev/null)"
}

# --- case 1: kernel make fails + tee fine + OLD Image present -> must fail ---
mkdir -p "$WORK/kernel-src/arch/arm64/boot"
touch "$WORK/kernel-src/arch/arm64/boot/Image"   # stale artifact from earlier run
rc=$(run_case c1_kernelfail testfam "TEST_KERNEL_RC=2")
[[ $rc == 99 ]] || fail "case 1: expected exit 99, got $rc (stale Image masked make failure)"
assert_err c1_kernelfail "Kernel was not built"

# --- case 2: everything succeeds -> proceeds, fresh .deb reaches DEB_STORAGE ---
rc=$(run_case c2_success testfam)
[[ $rc == 0 ]] || fail "case 2: expected exit 0, got $rc: $(tail -5 "$WORK/out_c2_success.txt")"
grep -q "HARNESS_COMPLETED_RC0" "$WORK/out_c2_success.txt" || fail "case 2: harness did not complete"
[[ -f $WORK/debs/linux-image-6.6.98-S1-A7ZTEST.deb ]] || fail "case 2: fresh .deb did not reach DEB_STORAGE"

# --- case 3: packaging fails with an OLD .deb present -> must fail, not move it ---
rm -f "$WORK/debs"/*   # case 2 moved a fresh deb in; start DEB_STORAGE empty
mkdir -p "$WORK/kernel-src/arch/arm64/boot"
touch "$WORK/kernel-src/arch/arm64/boot/Image"
touch "$WORK/linux-image-OLD-STALE.deb"   # leftover in the debs drop directory
rc=$(run_case c3_packfail testfam "TEST_PACK_RC=3")
[[ $rc == 99 ]] || fail "case 3: expected exit 99, got $rc (old .deb moved despite packaging failure)"
assert_err c3_packfail "Kernel packaging failed"
[[ -f $WORK/linux-image-OLD-STALE.deb ]] || fail "case 3: stale .deb was MOVED - false success"
[[ -z $(ls "$WORK/debs" 2>/dev/null) ]] || fail "case 3: DEB_STORAGE must stay empty on packaging failure"
rm -f "$WORK/linux-image-OLD-STALE.deb"

# --- case 4: tee (log pipe member) fails -> must fail even though make passed ---
mkdir -p "$WORK/kernel-src/arch/arm64/boot"
touch "$WORK/kernel-src/arch/arm64/boot/Image"
rc=$(run_case c4_teefail testfam "TEST_TEE_RC=1")
[[ $rc == 99 ]] || fail "case 4: expected exit 99, got $rc (successful tee masked pipeline member failure)"
assert_err c4_teefail "Kernel was not built"

# --- case 5: GPU modules build fails -> must fail ---
rc=$(run_case c5_gpufail sun60iw2 "TEST_GPU_RC=7")
[[ $rc == 99 ]] || fail "case 5: expected exit 99, got $rc (GPU make failure ignored)"
assert_err c5_gpufail "GPU modules build failed"

# --- case 6: GPU modules build + install succeed -> proceeds ---
rc=$(run_case c6_gpuok sun60iw2)
[[ $rc == 0 ]] || fail "case 6: expected exit 0, got $rc: $(tail -5 "$WORK/out_c6_gpuok.txt")"
grep -q "HARNESS_COMPLETED_RC0" "$WORK/out_c6_gpuok.txt" || fail "case 6: harness did not complete"

# --- cases 7/8: eval itself cannot publish PIPESTATUS; old artifacts remain ---
rc=$(run_case c7_evalfail testfam "TEST_FAIL_EVAL_CALL=1")
[[ $rc == 99 ]] || fail "case 7: missing compile statuses accepted, rc=$rc"
assert_err c7_evalfail "Kernel was not built"
touch "$WORK/linux-image-OLD-STALE.deb"
rc=$(run_case c8_packevalfail testfam "TEST_FAIL_EVAL_CALL=2")
[[ $rc == 99 ]] || fail "case 8: missing package statuses accepted, rc=$rc"
assert_err c8_packevalfail "Kernel packaging failed"
[[ -f $WORK/linux-image-OLD-STALE.deb ]] || fail "case 8: stale deb moved"

echo
if [[ $FAILURES -eq 0 ]]; then
	say "ALL CASES PASSED ($SCRIPT_UNDER_TEST)"
	exit 0
else
	say "$FAILURES CASE(S) FAILED"
	exit 1
fi
