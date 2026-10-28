# IMAGE-INTEGRATION — future hook (CANDIDATE TEXT ONLY; nothing applied)

This package is currently NOT wired into image assembly. When the fix is
approved for image inclusion, the minimal integration point (following the
existing convention in scripts/distributions.sh, cf. the
plymouth-theme-orangepi install block around L427) would be:

    # install a733-mesa2507 (per-app Wayland hardware GL, zero global change)
    if [[ $BOARD == orangepizero3w && $BUILD_DESKTOP == yes ]]; then
        if [[ -f "${DEB_STORAGE}/a733-mesa2507_25.0.7-r3_arm64.deb" ]]; then
            install_deb_chroot "${DEB_STORAGE}/a733-mesa2507_25.0.7-r3_arm64.deb"
        fi
    fi

plus producing the deb into DEB_STORAGE during package assembly
(external/packages convention). Nothing under userpatches/overlay, rootfs
caches, /etc, or /usr/lib is touched by the deb itself; no session default
changes — users opt in per app via a733-wayland-run.

Decision (owner: Codex/main): whether to ship it in images at all, and
whether glmark2-es2-wayland belongs in Recommends. Until then this file is
documentation only — do not apply.
