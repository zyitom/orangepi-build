# qa/repair-private-payload-qa.sh — usage & scope (Orin builder)

READ-ONLY offline QA of a mounted RC image, run by the Orin builder AFTER
the image is mounted read-only (the existing mount used by the standard
a733-final-acceptance flow). It is a small COMPLEMENT: kernel/DTB/P1/
branding checks remain in a733-final-acceptance.sh / ubuntu-desktop-check.sh
(run those first, same mount); this script covers only the private payload.

```
sudo bash external/packages/a733-mesa2507/qa/repair-private-payload-qa.sh \
     --root /mnt/<rc-image-root> --board orangepizero3w
# optional: --admindir <root>/var/lib/dpkg (default is exactly that)
```

Guarantees: refuses --root /; requires findmnt to prove the mount is ro;
performs zero writes; never executes target binaries (no Vulkan/EGL/GL/NPU);
missing REQUIRED items are FAIL (never SKIP); A7Z never claims camera.

Checks (all static):
- A a733-mesa2507: dpkg installed; /usr/bin/a733-wayland-run; EGL-vendor
  JSON fixed-prefix path; SIX frozen R3 full sha256 (verbatim from the
  packager's FROZEN_R3 — see ../packager/make-a733-mesa2507-deb.sh);
  SHA256SUMS excludes itself + self-checks; aliases → exact VERSIONED GLVND
  sonames with targets proven to exist INSIDE the image (ROOT-prefixed
  resolution — absolute symlinks are never followed onto the host);
  libegl1/libgles2/libglvnd0/libopengl0/libvulkan1 installed; system
  libegl-mesa0 still 25.2.8; private package file list confined to
  /opt/a733-mesa2507 + launcher + docs (system Mesa untouched).
- B vendor ICD json library_path resolves INSIDE the image (absolute /
  slash-relative-to-json / bare-filename via image dirs); every DT_NEEDED
  of the private ELFs resolves inside the image (pure readelf). Optional
  for the caller: a real read-only chroot `LD_TRACE_LOADED_OBJECTS=1`
  listing (native Orin arm64) for cross-check — the script never does it.
- C NPU pins (full sha256, sourced from ar0234-port/tools/hwtest/
  npu-nbg-runner/install-cvabi-shim.sh, verified against the local vendor
  payload): /opt/yolov5/yolov5 5cdd2677…, /lib/libopencv_core.so.4.5
  89641cd0…, /lib/libopencv_imgproc.so.4.5 686a8558…,
  /opt/yolov5/cvabi_wrap.so ce597494… (v5 product pin since 2026-10-28,
  source cvabi-wrap.c 36249fc3…, board A/B/C all PASS; the OLD edb9a654…
  remains the CE4-predecessor baseline pin used by
  scripts/rc/ce4_image_updater.py preflight — not a product pin);
  /opt/yolov5/yolo-launch.sh presence+x-bit (its sha is recorded,
  not pinned — the installer computes its own LAUNCH_SHA). No NPU run.
- D Zero3W only: ar0234-camera == 0.3.0 installed; service + udev rule
  present; reports (does NOT modify) that ar0234-3ad.service has NO
  camera-presence Condition (Restart=on-failure → would loop on a
  camera-less board; owner decision). cubiea7z: package not required,
  camera acceptance explicitly NOT claimed.

Output: per-check OK/FAIL/WARN lines on stdout, then HARDWARE-PENDING list
(hardware rendering on THIS image, NPU run, camera capture) — never claimed
as passed; final line OFFLINE-PASS (rc 0) or OFFLINE-FAIL (rc 1). Old
evidence 125/126 is history on the OLD image and is not re-claimed.
