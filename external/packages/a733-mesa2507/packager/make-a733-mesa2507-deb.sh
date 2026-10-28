#!/bin/bash
# make-a733-mesa2507-deb.sh (v2, Codex source-review fixes) — assemble the
# a733-mesa2507 private deb from the Orin-produced R3 bundle. Run on the
# Orin builder (arm64, noble): NO compilation — verify, relocate, regenerate
# prefix-dependent metadata, dpkg-deb. The producer bundle is NEVER mutated.
#
# v2 fixes vs v1 (review findings, all addressed):
#   F1 actual producer layout is ./opt/mesa2507-zinkwl/... (evidence
#      r3-logs-and-sums.txt) — normalize "./", strictly require the known
#      producer prefix, no invented layout.
#   F2 fresh SHA256SUMS excludes itself (! -name SHA256SUMS; the v1
#      redirection created the file before find listed it).
#   F3 Depends is sorted COMMA-joined (v1 space list was invalid control
#      syntax); explicit GLVND runtime deps added (alias targets are not
#      visible to payload-ELF scanning): libegl1 libgles2 libglvnd0
#      libopengl0. Aliases for unversioned names target canonical VERSIONED
#      sonames (no -dev files).
#   F4 symlink audit resolves targets (readlink -f): absolute targets must
#      EXACTLY equal the allowlisted versioned GLVND soname paths; relative
#      targets must resolve inside the staging prefix.
#   F5 (launcher, separate file) ICD library_path relative-basename per
#      Vulkan spec; Wayland socket may be wayland-N or absolute path.
#   F6 frozen R3 lib checksums embedded (producer evidence) and verified.
set -euo pipefail
umask 022

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATCH_DIR="$SCRIPT_DIR/../patches"
PREFIX="/opt/a733-mesa2507"
PRODUCER_PREFIX="opt/mesa2507-zinkwl"              # actual tar layout (evidence r3-logs-and-sums.txt)
BUNDLE_SHA="96698b91c1e7b500ea911b69fa8ba5f9d79fc85be199d8f4bc0e9945e3aae589"
declare -A FROZEN=(
 [0001-zink-dont-assert-geometryShader-for-IMG-proprietary-45d9d55cc110-backport.patch]="214bce56ff0221e451a2e293a24d5167049cfdac6c1b4fa63dbba55181b87de7"
 [0002-zink-revert-IMG-proprietary-geometryShader-reject-dca392b119d6-backport.patch]="999be67b59326b7d6520968d1f5617ae84d5e656332ffb7144905a74db06d581"
 [0003-move-wayland-drm-init-below-kopper-block.patch]="3ce40f42dd48b4f142514a1cb84e9beb5f3bd4896afc87b6eba99a8cd9ca2ee3"
 [0004-egl-wayland-use-DRM-path-for-zink-kopper-aware.patch]="09b8cb53374c9a922362fbfecee6c1e98ce7ab2c63cb7fc0b9ded1accd4c8b52"
)
# frozen R3 payload checksums — verbatim from the Orin producer evidence
# (lanes/zero3w-glm-orin-build/evidence-orin-mesa-frontend/r3-logs-and-sums.txt)
declare -A FROZEN_R3=(
 ["lib/aarch64-linux-gnu/libEGL_mesa.so.0.0.0"]="597d937dd71970f4879e994ae266b3c7af12f10893d39ab9f17d8ad40cd42294"
 ["lib/aarch64-linux-gnu/libgallium-25.0.7.so"]="cd02e72387f4bd738c448a8ac59e2a2e95f1acab367e61c73d1a941c30c450ee"
 ["lib/aarch64-linux-gnu/libgbm.so.1.0.0"]="cafbd88517f48463286037af231b8af9b409d04666b146e99eaf71371e93c3cc"
 ["lib/aarch64-linux-gnu/dri/libdril_dri.so"]="778e5ed23a67f5a9597a2d1326eb9eff981b473761cb2c03a513a53ee258ce8d"
 ["lib/aarch64-linux-gnu/gbm/dri_gbm.so"]="5f9c890595ca808d0327f69b8bfb3c18aa4d0a46483d4b414e0da1935e50cc38"
 ["share/drirc.d/00-mesa-defaults.conf"]="47d92a9ea932d92a14e01d5936b24812112e207127749f0d92dd7ce0cf4e9132"
)
# canonical VERSIONED GLVND sonames (runtime packages, no -dev files);
# both the unversioned and versioned alias names point at these.
GLVND_SONAMES="libEGL.so.1 libGLESv2.so.2 libGLdispatch.so.0 libOpenGL.so.0"
declare -A ALIAS_MAP=(
 [libEGL.so]=libEGL.so.1 [libEGL.so.1]=libEGL.so.1
 [libGLESv2.so]=libGLESv2.so.2 [libGLESv2.so.2]=libGLESv2.so.2
 [libGLdispatch.so.0]=libGLdispatch.so.0
 [libOpenGL.so]=libOpenGL.so.0 [libOpenGL.so.0]=libOpenGL.so.0
)
SYS_GLVND_DIR="/usr/lib/aarch64-linux-gnu"
# soname -> Debian package (real DT_NEEDED set of the zink-only build only)
declare -A SONAME_PKG=(
 [libEGL.so.1]=libegl1 [libGLESv2.so.2]=libgles2 [libOpenGL.so.0]=libopengl0
 [libGLdispatch.so.0]=libglvnd0 [libvulkan.so.1]=libvulkan1
 [libdrm.so.2]=libdrm2 [libexpat.so.1]=libexpat1
 [libz.so.1]=zlib1g [libzstd.so.1]=libzstd1
 [libxcb.so.1]=libxcb1 [libxcb-randr.so.0]=libxcb-randr0
 [libxcb-xfixes.so.0]=libxcb-xfixes0 [libxcb-shm.so.0]=libxcb-shm0
 [libxcb-dri3.so.0]=libxcb-dri3-0 [libxcb-present.so.0]=libxcb-present0
 [libxcb-sync.so.1]=libxcb-sync1 [libX11-xcb.so.1]=libx11-xcb1
 [libxshmfence.so.1]=libxshmfence1
 [libwayland-client.so.0]=libwayland-client0 [libwayland-server.so.0]=libwayland-server0
 [libstdc++.so.6]=libstdc++6 [libgcc_s.so.1]=libgcc-s1
 [libm.so.6]=libc6 [libc.so.6]=libc6 [ld-linux-aarch64.so.1]=libc6
)
# alias targets are provided by these GLVND runtime packages — declared
# explicitly because payload-ELF scanning cannot see the alias indirection
GLVND_PKGS="libegl1 libgles2 libglvnd0 libopengl0"
INTERNAL_SONAMES="libgallium-25.0.7.so libgbm.so.1 libdril_dri.so dri_gbm.so libEGL_mesa.so.0"

die() { printf 'make-a733-mesa2507-deb: FAIL: %s\n' "$*" >&2; exit 1; }
info() { printf 'make-a733-mesa2507-deb: %s\n' "$*"; }

[ $# -ge 1 ] && [ $# -le 2 ] || die "usage: $0 <r3-bundle.tar.gz> [outdir]"
BUNDLE="$(readlink -f "$1")"
OUTDIR="${2:-$(pwd)}"
[ -f "$BUNDLE" ] || die "bundle not found: $BUNDLE"
command -v dpkg-deb >/dev/null 2>&1 || die "dpkg-deb required (run on the Orin builder)"
command -v readelf   >/dev/null 2>&1 || die "readelf required (binutils)"

# ---- G0 frozen patch provenance ----
for p in "${!FROZEN[@]}"; do
   f="$PATCH_DIR/$p"
   [ -f "$f" ] || die "patch missing: $f"
   got="$(sha256sum "$f" | awk '{print $1}')"
   [ "$got" = "${FROZEN[$p]}" ] || die "patch hash mismatch: $p got=$got"
done
info "G0 ok: frozen patches verified (214bce56/999be67b/3ce40f42/09b8cb53)"

# ---- G1 producer bundle hash (never mutated) ----
got="$(sha256sum "$BUNDLE" | awk '{print $1}')"
[ "$got" = "$BUNDLE_SHA" ] || die "bundle sha256 mismatch: got=$got want=$BUNDLE_SHA"
info "G1 ok: bundle sha256 $BUNDLE_SHA"

WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
EX="$WORK/ex"; STG="$WORK/stage"; mkdir -p "$EX" "$STG$PREFIX"

# ---- G2 tar path safety: normalize "./", strict producer prefix ----
tar -tzf "$BUNDLE" | sed 's|^\./||' | grep -v '^$' > "$WORK/list.txt"
awk -v pp="$PRODUCER_PREFIX" '
   $0 ~ /^\// { print "ABS:" $0; exit 1 }
   { n = split($0, f, "/"); for (i=1;i<=n;i++) if (f[i] == "..") { print "DOTDOT:" $0; exit 1 } }
   $0 == "opt" || $0 == "opt/" { next }
   $0 == pp || $0 == pp "/" { next }
   index($0, pp "/") == 1 { next }
   { print "OUTSIDE:" $0; exit 1 }
' "$WORK/list.txt" || die "tar members outside ./$PRODUCER_PREFIX/ or unsafe paths"
info "G2 ok: $(wc -l < "$WORK/list.txt") members under ./$PRODUCER_PREFIX/"

tar -xzf "$BUNDLE" -C "$EX"
[ -d "$EX/$PRODUCER_PREFIX" ] || die "extracted producer prefix missing"

# ---- G3 checksums: embedded frozen table (+ any shipped sums file) ----
for rel in "${!FROZEN_R3[@]}"; do
   f="$EX/$PRODUCER_PREFIX/$rel"
   [ -f "$f" ] || die "producer file missing: $rel"
   got="$(sha256sum "$f" | awk '{print $1}')"
   [ "$got" = "${FROZEN_R3[$rel]}" ] || die "frozen checksum mismatch: $rel got=$got"
done
info "G3 ok: ${#FROZEN_R3[@]} frozen R3 checksums verified against producer files"
if [ -f "$EX/$PRODUCER_PREFIX/SHA256SUMS" ]; then
   # the shipped table lists ./opt/mesa2507-zinkwl/... paths -> its relative
   # base is the EXTRACTION ROOT, not the directory containing the file
   # (verified against the actual 96698b91 bundle)
   ( cd "$EX" && sha256sum -c "$PRODUCER_PREFIX/SHA256SUMS" --quiet ) \
      || die "producer SHA256SUMS verification failed"
   info "G3+: producer SHA256SUMS verified from extraction root"
fi

# ---- relocate payload into the fixed staging prefix (copies; producer untouched) ----
cp -a "$EX/$PRODUCER_PREFIX/." "$STG$PREFIX/"
# prefix-dependent + regenerated artifacts: producer JSON (old prefix) and
# any producer alias table; replaced below from canonical definitions
rm -f "$STG$PREFIX/share/glvnd/egl_vendor.d/50_mesa.json"
rm -rf "$STG$PREFIX/aliases"

# ---- canonical GLVND aliases: versioned soname targets only (F3/F4) ----
mkdir -p "$STG$PREFIX/aliases"
for s in $GLVND_SONAMES; do
   [ -e "$SYS_GLVND_DIR/$s" ] || die "system GLVND soname missing on builder: $SYS_GLVND_DIR/$s"
done
for a in "${!ALIAS_MAP[@]}"; do
   ln -s "$SYS_GLVND_DIR/${ALIAS_MAP[$a]}" "$STG$PREFIX/aliases/$a"
done
# regenerated EGL vendor JSON for THIS fixed prefix (producer-conformant path)
cat > "$STG$PREFIX/share/glvnd/egl_vendor.d/50_mesa.json" <<JSON
{
    "file_format_version": "1.0.0",
    "ICD": {
        "library_path": "$PREFIX/lib/aarch64-linux-gnu/libEGL_mesa.so.0.0.0"
    }
}
JSON

# ---- fresh payload checksums (exclude the checksum file itself — F2) ----
( cd "$STG$PREFIX" && find . -type f ! -name SHA256SUMS -print0 | sort -z \
   | xargs -0 sha256sum > SHA256SUMS )
( cd "$STG$PREFIX" && sha256sum -c SHA256SUMS --quiet ) || die "fresh SHA256SUMS self-check failed"

# ---- G4 symlink audit (resolved containment / exact allowlist — F4) ----
while IFS= read -r -d '' l; do
   tgt="$(readlink "$l")"
   case "$tgt" in
      /*) ok=0
           for s in $GLVND_SONAMES; do
              [ "$tgt" = "$SYS_GLVND_DIR/$s" ] && ok=1 && break
           done
           [ "$ok" -eq 1 ] || die "symlink target not allowlisted: $l -> $tgt" ;;
      *)  res="$(readlink -f "$l")"
           case "$res" in "$STG"*) ;; *) die "relative symlink escapes prefix: $l -> $tgt" ;; esac ;;
   esac
done < <(find "$STG" -type l -print0)
info "G4 ok: symlinks resolved+audited (in-prefix or exact GLVND soname)"

# ---- G5 NEEDED audit; sorted comma-joined Depends (F3) ----
: > "$WORK/needed.txt"
while IFS= read -r -d '' e; do
   readelf -d "$e" 2>/dev/null | sed -n 's/.*Shared library: \[\(.*\)\]$/\1/p' >> "$WORK/needed.txt"
done < <(find "$STG" -type f -name '*.so*' -print0)
sort -u "$WORK/needed.txt" -o "$WORK/needed.txt"
pkgs=""; undeclared=""
while IFS= read -r s; do
   case " $INTERNAL_SONAMES " in *" $s "*) continue ;; esac
   pkg="${SONAME_PKG[$s]:-}"
   if [ -z "$pkg" ]; then undeclared="$undeclared $s"; continue; fi
   case " $pkgs " in *" $pkg "*) ;; *) pkgs="$pkgs $pkg" ;; esac
done < "$WORK/needed.txt"
[ -z "$undeclared" ] || die "undeclared DT_NEEDED sonames (source-level review required):$undeclared"
for p in $GLVND_PKGS; do
   case " $pkgs " in *" $p "*) ;; *) pkgs="$pkgs $p" ;; esac
done
# libvulkan.so.1 is dlopened at runtime by zink (never DT_NEEDED), so the
# audit above cannot see it; both target rootfs have libvulkan1 installed.
# Declared explicitly per Orin-build review instruction (mechanical fix).
case " $pkgs " in *" libvulkan1 "*) ;; *) pkgs="$pkgs libvulkan1" ;; esac
[ -n "${pkgs// /}" ] || die "dependency set is empty"
deps="$(printf '%s\n' $pkgs | sed 's/^ //' | sort -u | paste -sd, - | sed 's/,/, /g')"
info "G5 ok: Depends = $deps"

# ---- deb assembly (no maintainer scripts; inert files only) ----
PKG="a733-mesa2507"; VER="25.0.7-r3"
mkdir -p "$STG/DEBIAN" "$STG/usr/bin" "$STG/usr/share/doc/$PKG"
install -m 0755 "$SCRIPT_DIR/../launcher/a733-wayland-run" "$STG/usr/bin/a733-wayland-run"
install -m 0644 "$SCRIPT_DIR/copyright" "$STG/usr/share/doc/$PKG/copyright"
install -m 0644 "$SCRIPT_DIR/../REBUILD-ON-ORIN.md" "$STG/usr/share/doc/$PKG/REBUILD-ON-ORIN.md"
install -m 0644 "$SCRIPT_DIR/../PATCHES-MANIFEST.md" "$STG/usr/share/doc/$PKG/PATCHES-MANIFEST.md"
cat > "$STG/DEBIAN/control" <<CTRL
Package: $PKG
Version: $VER
Architecture: arm64
Maintainer: zero3w project (see /usr/share/doc/$PKG/REBUILD-ON-ORIN.md)
Section: libs
Priority: optional
Depends: $deps
Recommends: glmark2-es2-wayland
Description: Private Mesa 25.0.7 zink stack for per-app native-Wayland
 hardware GL on Orange Pi Zero3W (A733, PowerVR BXM-4-64) via the vendor
 Vulkan ICD. Installs only under $PREFIX plus /usr/bin/a733-wayland-run;
 performs no global EGL/ICD/ldconfig changes and leaves the vendor
 compositor untouched.
CTRL
mkdir -p "$OUTDIR"
OUT="$OUTDIR/${PKG}_${VER}_arm64.deb"
dpkg-deb --build --root-owner-group "$STG" "$OUT"
info "built: $OUT"
sha256sum "$OUT"
info "readiness: deb assembly is the Orin builder's step AFTER Codex review;"
info "board install + retest: a733-wayland-run glmark2-es2-wayland -b build --validate"
