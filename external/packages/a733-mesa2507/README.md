# a733-mesa2507 — private Mesa 25.0.7 (zink→PowerVR) per-app Wayland GL

Durable, reviewable packaging of the board-VALIDATED R3 fix (2026-10-28,
evidence 123-126): stock EGL-Wayland clients render on hardware with
`zink Vulkan 1.3 (PowerVR B-Series BXM-4-64 MC1 (IMAGINATION_PROPRIETARY))`
through a private Mesa 25.0.7 build, driven per-process by
`a733-wayland-run`. glmark2-es2-wayland rc=0; loader identity proven with a
full LD_DEBUG trace.

What this is NOT: not a GNOME-session GPU migration; not a change to the
vendor compositor/DDK (untouched); not a global library/EGL/ICD/ldconfig
change (payload confined to /opt/a733-mesa2507 + /usr/bin/a733-wayland-run);
no software/CPU fallback (missing prerequisites are hard errors).

## Layout
- patches/ — the four frozen patches (exact sha256 in PATCHES-MANIFEST.md;
  the failed round-2 0003 is deliberately absent).
- packager/make-a733-mesa2507-deb.sh — runs on the Orin builder: verifies
  the producer bundle (sha256 96698b91…), safe tar handling, relocation to
  the fixed prefix, regenerates the EGL-vendor JSON (producer-conformant share/glvnd path) + canonical GLVND aliases (versioned-soname targets only),
  audits symlinks and DT_NEEDED (deps declared from the real NEEDED set
  only), then dpkg-deb (no compilation).
- packager/copyright — license/provenance (Mesa MIT; GLVND used, not
  redistributed; vendor blobs untouched).
- launcher/a733-wayland-run — the validated per-app wrapper (process-only
  env; validates prefix, aliases, ICD, normal-UID Wayland session; preserves
  args/exit status; no sudo/chmod/global writes).
- REBUILD-ON-ORIN.md — exact source/configure/artifact repro (≤4 jobs).
- IMAGE-INTEGRATION.md — future image-hook point (candidate text only;
  nothing in the build is wired to this package yet).

## Flow
Orin builder: rebuild per REBUILD-ON-ORIN.md → bundle (96698b91…) →
packager → a733-mesa2507_25.0.7-r3_arm64.deb → Codex review → main installs
on board and re-validates with
`a733-wayland-run glmark2-es2-wayland -b build --validate`.

Not committed to git until Codex review (project rule).
