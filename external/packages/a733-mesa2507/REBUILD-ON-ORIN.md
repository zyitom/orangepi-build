# REBUILD-ON-ORIN — exact repro of the a733-mesa2507 payload (Orin AGX, arm64)

Heavy builds are the dedicated Orin builder's job (≤4 jobs, one big build at
a time). This file is the complete input set; everything is hash-pinned.

## 1. Source
- https://snapshot.ubuntu.com/ubuntu/20250901T000000Z/pool/main/m/mesa/mesa_25.0.7.orig.tar.xz
  sha256 592272df3cf01e85e7db300c449df5061092574d099da275d19e97ef0510f8a6
  (debian.tar.xz dfaff063094eb86d3a04e188caa8ed2bc85048a2e81a0c59ea86641b826fae98 — packaging only, not needed)
- Apply patches/0001..0004 in order (`patch -p1 --fuzz=0` — the patches/
  directory is a sibling of this file inside external/packages/a733-mesa2507/),
  then verify the two source gates in PATCHES-MANIFEST.md (zink_screen.c
  44b52215…, platform_wayland.c bf7bb601…).

## 2. Configure (exact flags of the validated R3 build)
```
meson setup build-zink --prefix=/opt/mesa2507-zinkwl \
  -Dbuildtype=release -Db_ndebug=true \
  -Dgallium-drivers=zink \
  -Dplatforms=x11,wayland \
  -Dvulkan-drivers= -Dvulkan-layers= \
  -Dglvnd=enabled -Dshared-glapi=enabled \
  -Dgles1=disabled -Dgles2=enabled -Dopengl=true \
  -Degl=enabled -Dgbm=enabled -Dglx=disabled \
  -Dllvm=disabled \
  -Dvideo-codecs= -Dtools= -Dbuild-tests=false \
  -Dosmesa=false -Dgallium-va=disabled -Dgallium-vdpau=disabled \
  -Dgallium-xa=disabled -Dgallium-nine=false -Dgallium-rusticl=false \
  -Dteflon=false
ninja -C build-zink -j4
DESTDIR=<staging> ninja -C build-zink install
```
Container: the verified `mesa2507-build` noble arm64 container on Orin
(workspace /home/zyi/mesa2507-zink-20261028T020812Z). Deps (noble):
meson ≥1.4, ninja, pkg-config, python3-mako, bison, flex, libdrm-dev,
libwayland-dev, wayland-protocols, libexpat1-dev, zlib1g-dev, libzstd-dev,
libudev-dev, libglvnd-core-dev, libx11-xcb-dev, libxcb1-dev + dri3/present/
randr/xfixes/shm/sync devs, libxshmfence-dev. NO LLVM (=-Dllvm=disabled).

## 3. Validated artifact identity (R3 build, incremental over R1)
Full sha256 values, verbatim from the producer evidence
(lanes/zero3w-glm-orin-build/evidence-orin-mesa-frontend/r3-logs-and-sums.txt;
the packager embeds and re-verifies these against the bundle):
| file (relative to bundle ./opt/mesa2507-zinkwl/) | sha256 |
|---|---|
| lib/aarch64-linux-gnu/libEGL_mesa.so.0.0.0 | 597d937dd71970f4879e994ae266b3c7af12f10893d39ab9f17d8ad40cd42294 (GNU build-id 5521b8c22a5895049b5f45f21eaaa1561b818557) |
| lib/aarch64-linux-gnu/libgallium-25.0.7.so | cd02e72387f4bd738c448a8ac59e2a2e95f1acab367e61c73d1a941c30c450ee |
| lib/aarch64-linux-gnu/libgbm.so.1.0.0 | cafbd88517f48463286037af231b8af9b409d04666b146e99eaf71371e93c3cc |
| lib/aarch64-linux-gnu/dri/libdril_dri.so (+zink_dri.so link) | 778e5ed23a67f5a9597a2d1326eb9eff981b473761cb2c03a513a53ee258ce8d |
| lib/aarch64-linux-gnu/gbm/dri_gbm.so | 5f9c890595ca808d0327f69b8bfb3c18aa4d0a46483d4b414e0da1935e50cc38 |
| share/drirc.d/00-mesa-defaults.conf | 47d92a9ea932d92a14e01d5936b24812112e207127749f0d92dd7ce0cf4e9132 |
| share/glvnd/egl_vendor.d/50_mesa.json (producer, old prefix; packager regenerates) | cd3881df4227c13ca7f9cfe6c78820f21d5f7a00a41b299214f6f827e63be369 |
| INPUT-MANIFEST-r3.txt | 1222886c4ab3f9b0d2cb03944e8ea83d40eecaf8e2956e985fd0e67611b78cb1 |
| lib/aarch64-linux-gnu/pkgconfig/{dri,gbm}.pc | 4d40b9ca341af8072826eaefd9cbfe7a848837876d5a722a7ee96d6e1842ca8b9 / 2779681548c579fea22e606de496e6533d423b93e60b8eb9ae4dc1ef54ab1ba1 |
Producer tar layout: members are `./opt/mesa2507-zinkwl/…` (single fixed
prefix inside the bundle).
ELF gates measured: libEGL_mesa NEEDED libgallium-25.0.7.so (own soname);
no libLLVM*/libelf anywhere; all system deps are stable sonames
(drm/wayland/xcb/expat/z/zstd/stdc++/glvnd/vulkan).

## 4. Producer bundle (input to the packager; NEVER mutated)
Orin: /home/zyi/mesa2507-zink-20261028T020812Z/
mesa2507-zinkwl-r3-frontend-20261028T0244Z.tar.gz
sha256 96698b91c1e7b500ea911b69fa8ba5f9d79fc85be199d8f4bc0e9945e3aae589
(contains INPUT-MANIFEST-r3.txt + per-file SHA256SUMS). Board-deployed copy
was hash-verified before the passing runs (evidence 123-126).

## 5. Board validation status (main, evidence 123-126; per-process only)
- loader identity proven via LD_DEBUG=libs full log (378 lines): libEGL_mesa
  + libgallium resolved exclusively from the private prefix; canonical GLVND
  aliases mandatory (omitting them loaded the vendor /usr/local/lib GLVND
  and failed — evidence 124 vs 125).
- eglinfo Wayland platform: EGL 1.5 Mesa; renderer
  "zink Vulkan 1.3 (PowerVR B-Series BXM-4-64 MC1 (IMAGINATION_PROPRIETARY))".
- glmark2-es2-wayland -b build --validate: rc=0, same renderer.
- Env (exactly): LD_LIBRARY_PATH=<P>/aliases:<P>/lib/aarch64-linux-gnu,
  __EGL_VENDOR_LIBRARY_FILENAMES=<P>/share/glvnd/egl_vendor.d/50_mesa.json
  (packager regenerates this JSON for the fixed /opt/a733-mesa2507 prefix;
  the historical board runs used an equivalent JSON at the private prefix),
  LIBGL_DRIVERS_PATH=<P>/lib/aarch64-linux-gnu/dri,
  GBM_BACKENDS_PATH=<P>/lib/aarch64-linux-gnu/gbm,
  VK_DRIVER_FILES=/usr/share/vulkan/icd.d/img_icd.json,
  MESA_LOADER_DRIVER_OVERRIDE=zink, LIBGL_KOPPER_DISABLE=1.
- Scope: per-app path; GNOME session/compositor untouched; X11/Surfaceless
  sections of eglinfo still fail (not part of this fix); no CPU fallback.

## 6. Packaging (v2, review fixes applied)
../packager/make-a733-mesa2507-deb.sh (run on Orin builder, AFTER Codex
review): verifies patch+bundle hashes and the embedded frozen R3 checksum
table, normalizes the actual `./opt/mesa2507-zinkwl/` layout with strict
path gates, relocates to /opt/a733-mesa2507, regenerates the EGL-vendor
JSON at the producer-conformant path for the fixed prefix, recreates the
canonical GLVND aliases (unversioned names -> VERSIONED sonames only, no
-dev files), writes a fresh SHA256SUMS (excluding itself) and self-checks
it, resolves-and-audits every symlink (in-prefix or exact GLVND soname),
audits DT_NEEDED against the declared table, and builds the deb with a
sorted comma-joined Depends + explicit GLVND runtime packages. No
compilation; producer bundle never mutated.
READINESS-ONLY: shell syntax (bash -n) and the self-tests above prove
script mechanics, NOT a build or runtime pass — the deb build is the Orin
builder's step and board revalidation (a733-wayland-run glmark2-es2-wayland
-b build --validate) is main's step. Historical hardware PASS: evidence
125/126 (R3 per-app stock path).
