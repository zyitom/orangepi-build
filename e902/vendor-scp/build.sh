#!/bin/bash
# build.sh -- build the Allwinner (vendor) SCP firmware for the Orange Pi
# Zero 3W (A733 / sun60iw2p1) from the public Tina 5.0 source.
#
#   bash e902/vendor-scp/build.sh          # fetch (if needed), patch, build
#   bash e902/vendor-scp/build.sh --plan   # read-only production patch manifest
#   bash e902/vendor-scp/build.sh --debug-uart
#       debug variant: also applies patches-debug/ (console on S_UART0 = PL2/PL3,
#       115200, the FT232H on the host = /dev/ttyUSB1); output vendor-scp-debug.bin.
#       The vendor firmware is silent otherwise (uart_pin_not_used = 1, wrong pin
#       function 2). The debug patches are reverted again after the build.
#
# Output: e902/fw-out/vendor-scp.bin (+ entry in fw-out/SHA256SUMS)
#
# The vendor sources are fetched into e902/vendor-ref/ (git-ignored: the
# arisc repo carries no license file, so it is not redistributed here).
# Everything we change lives in patches/ and is applied on top of a pinned
# upstream commit, so the result is reproducible.
set -eu

HERE=$(cd "$(dirname "$0")" && pwd)
E=$(dirname "$HERE")
REF=$E/vendor-ref
OUT=$E/fw-out

# Keep experimental/untracked patches out of the production SCP implicitly.
PRODUCTION_PATCHES=(
	"$HERE/patches/0001-build-fix-for-gcc-14.patch"
	"$HERE/patches/0002-timer-extended-clock-from-SYS_CLK24M.patch"
	"$HERE/patches/0003-add-orangepi-zero3w-defconfig.patch"
	"$HERE/patches/0004-dram-para-zero-fallback.patch"
)
case "${1:-}" in
	--plan) sha256sum "${PRODUCTION_PATCHES[@]}" "$E/tools/scp-addrmap-boot0.py"; exit 0 ;;
	--clean) echo "REFUSED: --clean would discard the existing vendor tree. Preserve it and use a separate source checkout." >&2; exit 2 ;;
	''|--debug-uart) ;;
	*) echo "usage: $0 [--plan|--debug-uart]" >&2; exit 2 ;;
esac
JOBS=${JOBS:-4}
case "$JOBS" in 1|2|3|4) ;; *) echo "JOBS must be 1..4" >&2; exit 2 ;; esac

ARISC_URL=https://gitlab.com/tina5.0_aiot/lichee/arisc.git
ARISC_REV=0170020e421772d892d569dad5ef8b0faffc120a	# "import Tina 1.5.0 snapshot"
DRAMLIB_URL=https://gitlab.com/tina5.0_aiot/lichee/dramlib.git
DRAMLIB_REV=7142734a28641811a3a12dc094da1ed1ff38e2b6	# "aiot-linux-v1.5.0 release"
BRANCH=product-aiot-stable
DEFCONFIG=sun60iw2p1_opi_zero3w_defconfig

# Xuantie GCC (rv32emc needs _zicsr_zifencei spelled out on GCC >= 12)
TC=${TC:-$E/toolchains/Xuantie-900-gcc-elf-newlib-x86_64-V3.2.0}
MARCH="-mtune=e906 -mcmodel=medany -mabi=ilp32e -march=rv32emc_zicsr_zifencei -fsingle-precision-constant"

[ -x "$TC/bin/riscv64-unknown-elf-gcc" ] || {
	echo "toolchain not found: $TC (set TC=...; see e902/vendor-scp/README.md)"; exit 1; }
export PATH=$TC/bin:$PATH

fetch() {	# fetch <url> <dir> <rev>
	if [ ! -d "$2/.git" ]; then
		git clone --depth 1 --branch "$BRANCH" "$1" "$2"
	fi
	if [ "$(git -C "$2" rev-parse HEAD)" != "$3" ]; then
		[ -z "$(git -C "$2" status --porcelain)" ] || {
			echo "REFUSED: dirty vendor cache at $2; no checkout/reset performed" >&2; exit 2; }
		git -C "$2" fetch --depth 1 origin "$3"
		git -C "$2" checkout -q "$3"
	fi
}

mkdir -p "$REF" "$OUT"
fetch "$ARISC_URL" "$REF/arisc" "$ARISC_REV"
fetch "$DRAMLIB_URL" "$REF/dramlib" "$DRAMLIB_REV"

A=$REF/arisc
DEBUG_UART=0
[ "${1:-}" = "--debug-uart" ] && DEBUG_UART=1
# A prior experiment may already be applied in this cache. Omitting its patch
# from the list is insufficient: refuse instead of building the modified tree
# or silently removing someone's work.
if [ -e "$A/ar100s/driver/drdy/drdy.c" ]; then
	echo "REFUSED: DRDY experiment exists in vendor cache; preserve it and use a separate production checkout" >&2
	exit 2
fi

# apply our patches once (idempotent: skip a patch that is already in)
for p in "${PRODUCTION_PATCHES[@]}"; do
	if git -C "$A" apply --check "$p" 2>/dev/null; then
		git -C "$A" apply "$p"
		echo "applied  $(basename "$p")"
	elif git -C "$A" apply --reverse --check "$p" 2>/dev/null; then
		echo "present  $(basename "$p")"
	else
		echo "ERROR: $(basename "$p") neither applies nor is present -- preserve this tree and use a separate checkout"; exit 1
	fi
done

NAME=vendor-scp
if [ $DEBUG_UART = 1 ]; then
	NAME=vendor-scp-debug
	for p in "$HERE"/patches-debug/*.patch; do
		git -C "$A" apply "$p" && echo "applied  debug/$(basename "$p")"
	done
	# put the tree back to the production state whatever happens
	# (newest first: later debug patches may carry earlier ones as context)
	trap 'for p in $(ls "$HERE"/patches-debug/*.patch | sort -r); do git -C "$A" apply -R "$p"; done' EXIT
fi

cd "$A/ar100s"
make clean >/dev/null 2>&1 || true
make "$DEFCONFIG"
make -j"$JOBS" LICHEE_DRAMLIB_PATH="$REF/dramlib" MARCH_FLAGS="$MARCH"

cp scp.bin "$OUT/$NAME.bin"
# libdram must program boot0's LPDDR5 address map, or DRAM comes back from
# deep standby with every 64-byte block moved (see the tool's header)
python3 "$E/tools/scp-addrmap-boot0.py" scp.elf "$OUT/$NAME.bin"
cp scp.elf "$OUT/$NAME.elf"
cd "$OUT"
{ grep -v " $NAME.bin\$" SHA256SUMS 2>/dev/null || true; sha256sum $NAME.bin; } > SHA256SUMS.tmp
mv SHA256SUMS.tmp SHA256SUMS

sz=$(stat -c%s $NAME.bin)
echo
echo "built $OUT/$NAME.bin: $sz bytes, sha256 $(sha256sum $NAME.bin | cut -d' ' -f1)"
# SRAM A2 budget: image is loaded at 0x40004000, stack sits at 0x4002EC00
end=$(riscv64-unknown-elf-nm $NAME.elf | awk '$3=="_end"||$3=="__bss_end"||$3=="_ebss"{print $1; exit}')
[ -n "$end" ] && echo "bss end 0x$end (must stay below the stack at 0x4002ec00)"
# The stack grows down from 0x4002ec00 into whatever .bss leaves free. A debug
# build with 1636 bytes left overflowed on the standby path (10-09: the SCP
# went silent right after the last "cpu op req"); 1988 bytes still worked.
if [ -n "$end" ]; then
	room=$((0x4002ec00 - 0x$end))
	echo "stack room $room bytes"
	[ $room -ge 2048 ] || { echo "ERROR: less than 2 KiB of stack left -- drop debug code"; exit 1; }
fi
