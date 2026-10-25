#!/usr/bin/env bash
# Packaging integrity guard for sun60iw2 images (GPU user space).
#
# packages/bsp installs the Vulkan/OpenCL ICD manifests (img_icd.json,
# pvr.icd) unconditionally, while the IMG user space they point at comes from
# the vendor xserver deb: for noble/bookworm (and other non-bullseye
# releases) the libs are extracted in family_tweaks_s, for
# bullseye/resolute/trixie desktop the whole deb is dpkg-installed later in
# the same function. This script must only be called AFTER all of those
# paths ran, so a missing sun60iw2_packages checkout turns into a build
# error (desktop) instead of a silently shipped image with orphan ICDs.
#
# Beyond filename globs, it resolves the ICD manifests' declared
# library_path inside the image root (absolute symlink targets are resolved
# against the image, never against the host) and verifies the rgx firmware
# and per-kernel pvrsrvkm.ko.
#
# Usage: sun60iw2-gpu-guard.sh <SDCARD>   (exit 0 = consistent, 1 = broken)
sdcard="$1"

fail() {
	echo "GPU-GUARD-FAIL: $1" >&2
	exit 1
}

# Resolve a path inside the image root, following symlinks relative to that
# root (an absolute symlink target must NOT be resolved against the host).
# Prints the resolved image-relative path, exit 1 if it does not reach a
# regular file (dangling/looped/missing).
resolve_in_root() {
	local root=$1 path=${2#/} target i
	for i in 1 2 3 4 5 6 7 8; do
		if [[ ! -e $root/$path ]]; then
			return 1
		fi
		if [[ ! -L $root/$path ]]; then
			[[ -f $root/$path ]] && { echo "/$path"; return 0; }
			return 1
		fi
		target=$(readlink "$root/$path") || return 1
		if [[ $target == /* ]]; then
			path=${target#/}
		else
			path=$(dirname "$path")/$target
		fi
		path=$(realpath -m --relative-to=/ "/$path")
	done
	return 1
}

[[ -n $sdcard && -d $sdcard ]] || fail "image root '$sdcard' does not exist"

if [[ -f $sdcard/usr/share/vulkan/icd.d/img_icd.json ]]; then
	# the real target the loader will dlopen: the manifest's library_path
	lib_path=$(sed -n 's/.*"library_path"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' \
		"$sdcard/usr/share/vulkan/icd.d/img_icd.json" | head -1)
	[[ -n $lib_path ]] || fail "img_icd.json has no library_path"
	resolve_in_root "$sdcard" "$lib_path" >/dev/null \
		|| fail "img_icd.json library_path '$lib_path' does not resolve to a regular file inside the image; populate external/cache/sources/sun60iw2_packages (branch sun60iw2_packages) and rebuild"
	shopt -s nullglob
	fw=($sdcard/lib/firmware/rgx.*)
	[[ ${#fw[@]} -gt 0 ]] || fail "img_icd.json installed but no /lib/firmware/rgx.* firmware present; the vendor xserver deb was not extracted"
	shopt -u nullglob
fi

if [[ -f $sdcard/etc/OpenCL/vendors/pvr.icd ]]; then
	ocl_lib=$(tr -d '[:space:]' < "$sdcard/etc/OpenCL/vendors/pvr.icd")
	[[ -n $ocl_lib ]] || fail "pvr.icd is empty"
	resolve_in_root "$sdcard" "$ocl_lib" >/dev/null \
		|| fail "pvr.icd target '$ocl_lib' does not resolve to a regular file inside the image; populate external/cache/sources/sun60iw2_packages and rebuild"
fi

shopt -s nullglob
kdirs=("$sdcard"/lib/modules/*/)
shopt -u nullglob
[[ ${#kdirs[@]} -gt 0 ]] || fail "no installed kernel under $sdcard/lib/modules"
for d in "${kdirs[@]}"; do
	[[ -f ${d}extra/pvrsrvkm.ko ]] || fail "pvrsrvkm.ko missing from installed kernel $d; rebuild the kernel so .tmp/gpu_modules_sun60iw2/pvrsrvkm.ko exists"
done

echo "GPU-GUARD-OK: ICDs resolve, firmware present, pvrsrvkm in ${#kdirs[@]} kernel(s)"
