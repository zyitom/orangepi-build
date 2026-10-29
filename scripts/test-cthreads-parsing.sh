#!/usr/bin/env bash
# Lightweight verification of the CTHREADS/BUILD_JOBS precedence in
# scripts/main.sh (2026-10-30 fix): a command-line CTHREADS must survive,
# unset CTHREADS gets the defaults, BUILD_JOBS keeps top priority.
# The block is extracted verbatim from main.sh and executed with stubs,
# so the test fails automatically if main.sh drifts.
set -u
MAIN=$(dirname "$(readlink -f "$0")")/main.sh
BLOCK=$(mktemp)
trap 'rm -f "$BLOCK"' EXIT

# extract the actual block from main.sh: from "CPUS=$(grep -c" through the
# closing fi of the BUILD_JOBS override
start=$(grep -n '^CPUS=' "$MAIN" | head -1 | cut -d: -f1)
end=$(grep -n 'CTHREADS="-j${BUILD_JOBS}"' "$MAIN" | head -1 | cut -d: -f1)
[ -n "$start" ] && [ -n "$end" ] || { echo "FAIL: block markers not found"; exit 1; }
sed -n "${start},$((end+1))p" "$MAIN" > "$BLOCK"
tail -1 "$BLOCK" | grep -q '^fi$' || { echo "FAIL: block extraction broken (no closing fi)"; exit 1; }
# and the guards must be present exactly in both branches
n=$(grep -c '\[\[ -z \${CTHREADS} \]\] && CTHREADS=' "$BLOCK")
[ "$n" = 2 ] || { echo "FAIL: expected 2 guarded defaults, found $n"; exit 1; }
echo "block-extracted-and-guarded: OK"

run_case() {
	# $1=env-assignments, $2=USEALLCORES value; prints resulting CTHREADS
	local envs=$1 useall=$2
	bash -c '
		exit_with_error() { echo "EXIT_WITH_ERROR:$2"; exit 42; }
		call_extension_method() { :; }
		USEALLCORES=$3
		eval "$2"
		source "$1"
		echo "$CTHREADS"
	' _ "$BLOCK" "$envs" "$useall"
}

fails=0
CPUS=$(grep -c 'processor' /proc/cpuinfo)
r=$(run_case "" yes);          [ "$r" = "-j$((CPUS + CPUS/2))" ] && echo "T1 default-all-cores:     OK ($r)" || { echo "T1 FAIL: got '$r'"; fails=$((fails+1)); }
r=$(run_case "" no);           [ "$r" = "-j1" ]  && echo "T2 default-useall-no:    OK ($r)" || { echo "T2 FAIL: got '$r'"; fails=$((fails+1)); }
r=$(run_case "CTHREADS=-j4" yes); [ "$r" = "-j4" ] && echo "T3 preset-CTHREADS kept: OK ($r)" || { echo "T3 FAIL: got '$r'"; fails=$((fails+1)); }
r=$(run_case "CTHREADS=-j4" no);  [ "$r" = "-j4" ] && echo "T4 preset-beats-useall:  OK ($r)" || { echo "T4 FAIL: got '$r'"; fails=$((fails+1)); }
r=$(run_case "CTHREADS=-j4 BUILD_JOBS=2" yes); [ "$r" = "-j2" ] && echo "T5 BUILD_JOBS priority:  OK ($r)" || { echo "T5 FAIL: got '$r'"; fails=$((fails+1)); }
r=$(run_case "BUILD_JOBS=4" yes); [ "$r" = "-j4" ] && echo "T6 BUILD_JOBS alone:     OK ($r)" || { echo "T6 FAIL: got '$r'"; fails=$((fails+1)); }
r=$(run_case "BUILD_JOBS=abc" yes); [ "$r" = "EXIT_WITH_ERROR:abc" ] && echo "T7 BUILD_JOBS invalid:   OK ($r)" || { echo "T7 FAIL: got '$r'"; fails=$((fails+1)); }

[ "$fails" = 0 ] && echo "ALL-PASS" || { echo "FAILURES=$fails"; exit 1; }
