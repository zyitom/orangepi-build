# a733-mesa2507 — frozen patch provenance (exact, nothing else applied)

| # | file | sha256 | origin |
|---|---|---|---|
| 0001 | patches/0001-zink-dont-assert-geometryShader-for-IMG-proprietary-45d9d55cc110-backport.patch | 214bce56ff0221e451a2e293a24d5167049cfdac6c1b4fa63dbba55181b87de7 | backport of upstream `45d9d55cc110df73c38db25e0254b7118268e157` ("zink: don't assert geometryShader for IMG proprietary driver", Icenowy Zheng, 2025-06-05) |
| 0002 | patches/0002-zink-revert-IMG-proprietary-geometryShader-reject-dca392b119d6-backport.patch | 999be67b59326b7d6520968d1f5617ae84d5e656332ffb7144905a74db06d581 | backport of upstream `dca392b119d6898844e5e0e92fb4a4d833ef3c4e` (Revert "zink: reject Imagination proprietary driver w/o geometryShader", same author/date) |
| 0003 | patches/0003-move-wayland-drm-init-below-kopper-block.patch | 3ce40f42dd48b4f142514a1cb84e9beb5f3bd4896afc87b6eba99a8cd9ca2ee3 | relocation-only form of upstream `cad6ae5c6c60d3a5b51cf1dd631e27ea51a3d8bf` scope (Faith Ekstrand, 2025-07-14 series); corrected move (round 3) after the round-2 form failed to compile (implicit-decl of swrast helpers) |
| 0004 | patches/0004-egl-wayland-use-DRM-path-for-zink-kopper-aware.patch | 09b8cb53374c9a922362fbfecee6c1e98ce7ab2c63cb7fc0b9ded1accd4c8b52 | semantics of upstream `938932edb2a59d9c2202b2e459d4ea741f2c913e` ("egl/wayland: Use the DRM path for Zink when !ForceSoftware") + kopper_loader_extensions array byte-equal to upstream 25.2.8 |

Base: Mesa 25.0.7 (tag commit `742a20f48c59e8649533c84c4d49dd95b403f5da`;
Ubuntu source package 25.0.7-0ubuntu0.24.04.2, orig sha256
`592272df3cf01e85e7db300c449df5061092574d099da275d19e97ef0510f8a6`).
Post-patch source gates (measured on Orin, REPAIR-MESA-FRONTEND-R3-RESULT):
`src/gallium/drivers/zink/zink_screen.c` = 44b52215feea8909ac9de8b7bd3e38c67ae853a737544e0abe69a7bf0352fccf (0001+0002);
`src/egl/drivers/dri2/platform_wayland.c` = bf7bb6019442867bc44b5db090cd45a03dc367b9f044bce321f01cf234ce821a (0003+0004).
Apply order: 0001 → 0002 → 0003 → 0004, `patch -p1 --fuzz=0`.

The FAILED round-2 0003 (b738bf2f…) / 0004 (2095d6d6…) are NOT used here;
history and root cause: lane zero3w-glm-wayland proposal-round2/
SUPERSEDED-BY-ROUND3.txt + zero3w-glm-orin-build evidence-orin-mesa-frontend/.
Upstream diffs for all five series commits are archived in lane
zero3w-glm-wayland proposal-round{2,3}/reference/.

License of the patched source: MIT (Mesa upstream, see docs/license.rst in
the pinned orig tarball; GLVND — used unmodified from the system via
aliases — is likewise MIT).
