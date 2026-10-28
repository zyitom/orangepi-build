#!/usr/bin/env python3
"""ce4_image_updater.py -- fail-closed offline updater for the CE4 RC images.

Replaces ONLY the kernel payload inside an already-assembled CE4 image copy:
  boot/vmlinux-$KVER, boot/System.map-$KVER, boot/config-$KVER, boot/uImage,
  /var/lib/dpkg/info/linux-image-current-sun60iw2.md5sums,
  /var/lib/dpkg/status (Version + Installed-Size of that one package).

Design rules (from the 2026-10-28 host-write incident):
  * Never trust an empty/foreign mount: every mount is created by this tool on
    its own loop device, and mount identity is proven through findmnt (SOURCE)
    and losetup (BACK-FILE/OFFSET/SIZELIMIT) before anything is written.
  * MBR partition offset is parsed from the image, never hard-coded; the
    expected start LBA is only a cross-check.
  * No writes before all preflight/mount/content checks pass.  Each target is
    re-guarded immediately before its atomic write: resolved inside the mount
    root, parent st_dev == mount st_dev, mount still active on our loop.
  * No assert() for security checks (asserts vanish under -O); explicit
    UpdaterError failures.
  * Cleanup only removes resources this process created (its own mountpoint
    dirs, loop devices, temp dirs) and never masks the primary error.
  * No postinst/depmod/initramfs/finalizer is executed.

Test hook: the `Ops` interface is stubbed by test_ce4_image_updater.py for
logic tests.  Real loop/mount execution must be reviewed and run by the exec
lane inside a privileged arm64 container.
"""

from __future__ import annotations

import argparse
import contextlib
import dataclasses
import errno
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path, PurePosixPath

KVER_DEFAULT = "6.6.98-rt58-sun60iw2"
PKG = "linux-image-current-sun60iw2"
SECTOR = 512
GENERATED_INDEX = (
    "modules.dep", "modules.dep.bin", "modules.alias",
    "modules.alias.bin", "modules.symbols", "modules.symbols.bin",
)
PROTECTED_BOOT = (
    "boot/uInitrd", "boot/uInitrd-{kv}", "boot/initrd.img-{kv}",
    "boot/boot.scr", "boot/boot.cmd", "boot/orangepiEnv.txt", "boot/boot.bmp",
    "lib/modules/{kv}/extra/pvrsrvkm.ko",
)
UIMAGE_LOAD = 0x41000000
UIMAGE_OS, UIMAGE_ARCH, UIMAGE_TYPE, UIMAGE_COMP = 5, 2, 2, 0

# Successor version whitelist: the ORIGINAL CE3->CE4 transition (+ce4) and the
# opt-in ACL/NPU successor line (+ce4.aclN).  Nothing else is accepted.
_VERSION_RE = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+\+ce4(?:\.acl[0-9]+)?")


def valid_version(v: str) -> bool:
    return _VERSION_RE.fullmatch(v) is not None


# Launcher self-update (opt-in): the ONLY non-dpkg file this tool may rewrite.
# The pin table below mirrors the identity pins INSIDE the tracked launcher
# (yolo-launch.sh v2.2); the source of truth for those values stays there.
# Tests substitute this module constant; production keeps these values.
LAUNCHER_REL = "opt/yolov5/yolo-launch.sh"
SHIM_REL = "opt/yolov5/cvabi_wrap.so"
LAUNCHER_PIN_TABLE = {
    "opt/yolov5/yolov5":
        "5cdd267764dc351b0e28dd82e6e040934129967e5d192da813b2b155564ef2f1",
    SHIM_REL:
        "edb9a65400ce9fc6d657bc9ef9880437eaae80c0460ea74952387ff81599b474",
    "lib/libopencv_core.so.4.5":
        "89641cd004221797c3f02cc8fd8f31189de7fedfb518db2c2c99dc9d7ec8e375",
    "lib/libopencv_imgproc.so.4.5":
        "686a8558599ca301bc669a2e3ffccfd50035cd3bacf0fe85b22d20d137adb7b6",
}


def launcher_update_requested(cfg: "Config") -> bool:
    return any(o is not None for o in
               (cfg.expected_old_launcher_sha, cfg.new_launcher_source,
                cfg.new_launcher_sha))


def shim_update_requested(cfg: "Config") -> bool:
    return any(o is not None for o in
               (cfg.expected_old_shim_sha, cfg.new_shim_source,
                cfg.new_shim_sha))


class UpdaterError(RuntimeError):
    pass


def require(cond: bool, msg: str) -> None:
    if not cond:
        raise UpdaterError(msg)


# --------------------------------------------------------------------------- #
# hashing / paths
# --------------------------------------------------------------------------- #
def sha256_file(path: str, limit: int | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1 << 20) if limit is None else f.read(min(1 << 20, limit))
            if not chunk:
                break
            h.update(chunk)
            if limit is not None:
                limit -= len(chunk)
                if limit <= 0:
                    break
    return h.hexdigest()


def md5_file(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def realpath(p: str) -> str:
    return os.path.realpath(os.path.abspath(p))


def inside(path: str, root: str) -> bool:
    try:
        return os.path.commonpath([realpath(path), realpath(root)]) == realpath(root)
    except ValueError:
        return False


def require_regular_abs(path: str, what: str, root: str | None = None) -> str:
    require(os.path.isabs(path), f"{what}: must be an absolute path: {path!r}")
    require(os.path.lexists(path), f"{what}: does not exist: {path}")
    require(not os.path.islink(path), f"{what}: symlink not accepted: {path}")
    st = os.stat(path)
    require(stat.S_ISREG(st.st_mode), f"{what}: not a regular file: {path}")
    require(not (stat.S_ISBLK(st.st_mode) or stat.S_ISCHR(st.st_mode)),
            f"{what}: block/char device not accepted")
    require(st.st_size > 0, f"{what}: empty file: {path}")
    if root is not None:
        require(inside(path, root), f"{what}: not under {root}: {path}")
    return realpath(path)


def require_dir_abs(path: str, what: str) -> str:
    require(os.path.isabs(path), f"{what}: must be absolute: {path!r}")
    require(os.path.isdir(path) and not os.path.islink(path),
            f"{what}: not a real directory: {path}")
    return realpath(path)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        n = os.write(fd, view)
        require(n > 0, "short write")
        view = view[n:]


def atomic_write(path: str, data: bytes, mode: int = 0o644, uid: int = 0, gid: int = 0) -> None:
    d = os.path.dirname(path)
    fd, tmp = tempfile.mkstemp(prefix=".ce4tmp.", dir=d)
    try:
        try:
            os.fchmod(fd, mode)
            if os.geteuid() == 0:
                os.fchown(fd, uid, gid)
            _write_all(fd, data)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, path)
        dfd = os.open(d, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def atomic_copy(src: str, dst: str, mode: int = 0o644) -> None:
    d = os.path.dirname(dst)
    fd, tmp = tempfile.mkstemp(prefix=".ce4tmp.", dir=d)
    try:
        try:
            os.fchmod(fd, mode)
            if os.geteuid() == 0:
                os.fchown(fd, 0, 0)
            with open(src, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    _write_all(fd, chunk)
            os.fsync(fd)
        finally:
            os.close(fd)
        os.replace(tmp, dst)
        dfd = os.open(d, os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


# --------------------------------------------------------------------------- #
# MBR
# --------------------------------------------------------------------------- #
def parse_mbr_partition(image: str, index: int) -> tuple[int, int]:
    require(index in (1, 2, 3, 4), "partition index must be 1..4")
    size = os.stat(image).st_size
    require(size >= SECTOR, "image smaller than one sector")
    with open(image, "rb") as f:
        mbr = f.read(SECTOR)
    require(len(mbr) == SECTOR and mbr[510:512] == b"\x55\xaa", "bad MBR signature")
    e = mbr[446 + (index - 1) * 16: 446 + index * 16]
    ptype = e[4]
    status = e[0]
    lba = int.from_bytes(e[8:12], "little")
    nsec = int.from_bytes(e[12:16], "little")
    require(status in (0x00, 0x80), f"partition {index}: bad status {status:#x}")
    require(ptype == 0x83, f"partition {index}: not Linux 0x83 (type {ptype:#x})")
    require(lba > 0 and nsec > 0, f"partition {index}: zero lba/sectors")
    start = lba * SECTOR
    length = nsec * SECTOR
    require(start + length <= size, f"partition {index}: beyond image end")
    require(start >= SECTOR, "partition starts inside MBR")
    return start, length


# --------------------------------------------------------------------------- #
# ops / mounts
# --------------------------------------------------------------------------- #
def run_checked(argv: list[str], what: str) -> subprocess.CompletedProcess:
    cp = subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if cp.returncode != 0:
        raise UpdaterError(f"{what} failed rc={cp.returncode}: {' '.join(argv)}\n"
                           f"stdout={cp.stdout.strip()}\nstderr={cp.stderr.strip()}")
    return cp


class Ops:
    """Real system operations.  Tests subclass/replace this."""

    def losetup_attach(self, image: str, offset: int, sizelimit: int, read_only: bool) -> str:
        argv = ["losetup", "--find", "--show"]
        if read_only:
            argv.append("-r")
        argv += ["-o", str(offset), "--sizelimit", str(sizelimit), image]
        return run_checked(argv, "losetup attach").stdout.strip()

    def losetup_detach(self, loop: str) -> None:
        if os.path.exists(loop):
            run_checked(["losetup", "-d", loop], "losetup detach")

    def mount(self, loop: str, mnt: str, read_only: bool) -> None:
        opts = "ro,noload" if read_only else "rw"
        run_checked(["mount", "-o", opts, loop, mnt], "mount")

    def umount(self, mnt: str) -> None:
        run_checked(["umount", mnt], "umount")

    def findmnt(self, mnt: str) -> tuple[str, str, str]:
        cp = run_checked(["findmnt", "-n", "-o", "SOURCE,FSTYPE,OPTIONS", "--target", mnt],
                         "findmnt")
        parts = cp.stdout.strip().split(None, 2)
        require(len(parts) == 3, f"findmnt: unexpected output: {cp.stdout!r}")
        return parts[0], parts[1], parts[2]

    def loop_backfile(self, loop: str) -> tuple[str, int, int]:
        cp = run_checked(["losetup", "--list", "--json", "--output",
                          "NAME,BACK-FILE,OFFSET,SIZELIMIT", loop], "losetup list")
        try:
            dev = json.loads(cp.stdout)["loopdevices"][0]
            return dev["back-file"], int(dev["offset"]), int(dev["sizelimit"])
        except (KeyError, IndexError, ValueError, json.JSONDecodeError) as exc:
            raise UpdaterError(f"losetup list: cannot parse: {exc}: {cp.stdout!r}") from exc

    def check_privileges(self) -> None:
        require(os.geteuid() == 0,
                "--execute needs root inside a privileged container (loop/mount)")

    def is_mount(self, path: str) -> bool:
        return os.path.ismount(path)

    def st_dev(self, path: str) -> int:
        return os.stat(path).st_dev


class MountedImage:
    """Owns exactly one loop device and one mountpoint; cleans up only those."""

    def __init__(self, ops: Ops, image: str, start: int, length: int, read_only: bool):
        self.ops = ops
        self.image = image
        self.offset = start
        self.sizelimit = length
        self.read_only = read_only
        self.loop: str | None = None
        self.mnt: str | None = None
        self._mounted = False
        self._created_dir: str | None = None
        self.cleanup_errors: list[str] = []
        self.leftovers: list[str] = []

    def __enter__(self) -> "MountedImage":
        self.loop = self.ops.losetup_attach(self.image, self.offset, self.sizelimit,
                                            self.read_only)
        require(isinstance(self.loop, str) and self.loop.startswith("/dev/loop"),
                f"losetup returned unexpected device: {self.loop!r}")
        self.mnt = tempfile.mkdtemp(prefix="ce4mnt-")
        self._created_dir = os.path.abspath(self.mnt)
        try:
            self.ops.mount(self.loop, self.mnt, self.read_only)
            self._mounted = True
            self.verify_identity()
        except BaseException as exc:
            self.close(suppress=True)
            self.report_cleanup(exc)
            raise
        return self

    def verify_identity(self) -> None:
        require(self.loop is not None and self.mnt is not None, "mount not initialised")
        require(self.ops.is_mount(self.mnt), f"not a mountpoint: {self.mnt}")
        require(not os.path.islink(self.mnt), f"mountpoint is a symlink: {self.mnt}")
        src, fstype, opts = self.ops.findmnt(self.mnt)
        require(realpath(src) == realpath(self.loop),
                f"findmnt source {src!r} is not our loop {self.loop!r}")
        require(fstype == "ext4", f"unexpected filesystem {fstype!r}")
        oset = set(opts.split(","))
        if self.read_only:
            require("ro" in oset, f"base mount not read-only: {opts!r}")
            require("noload" in oset or "norecovery" in oset,
                    f"base mount lacks noload/norecovery: {opts!r}")
        else:
            require("rw" in oset and "ro" not in oset,
                    f"target mount not rw: {opts!r}")
        back, off, lim = self.ops.loop_backfile(self.loop)
        require(realpath(back) == realpath(self.image),
                f"loop back-file {back!r} is not image {self.image!r}")
        require(off == self.offset and lim == self.sizelimit,
                f"loop offset/sizelimit mismatch ({off},{lim}) != ({self.offset},{self.sizelimit})")
        require(self.ops.st_dev(self.mnt) != self.ops.st_dev("/"),
                "mountpoint st_dev equals host root: refusing to write")

    def _loop_is_ours(self) -> bool:
        if not self.loop:
            return False
        try:
            back, off, lim = self.ops.loop_backfile(self.loop)
        except Exception as exc:  # noqa: BLE001
            self.cleanup_errors.append(f"cannot verify loop {self.loop}: {exc}")
            return False
        return (realpath(back) == realpath(self.image)
                and off == self.offset and lim == self.sizelimit)

    def _finish_cleanup(self, errs: list[str], leftovers: list[str], suppress: bool) -> None:
        self.cleanup_errors = errs
        self.leftovers = leftovers
        if errs or leftovers:
            msg = "; ".join(errs + [f"LEFTOVER {x}" for x in leftovers])
            if not suppress:
                raise UpdaterError("cleanup failed: " + msg)

    def report_cleanup(self, exc: BaseException | None = None) -> None:
        for e in self.cleanup_errors:
            print(f"CE4-UPDATER-CLEANUP-ERROR: {e}", file=sys.stderr)
            if exc is not None:
                with contextlib.suppress(Exception):
                    exc.add_note(f"cleanup error: {e}")
        for x in self.leftovers:
            print(f"CE4-UPDATER-CLEANUP-LEFTOVER: {x}", file=sys.stderr)
            if exc is not None:
                with contextlib.suppress(Exception):
                    exc.add_note(f"leftover resource: {x}")

    def close(self, suppress: bool) -> None:
        errs: list[str] = list(self.cleanup_errors)
        leftovers: list[str] = list(self.leftovers)
        # Phase 1: unmount first, and never continue to detach/remove if it
        # still looks mounted.  Deleting a still-mounted rw image directory
        # would recursively delete the whole filesystem.  Check is_mount even
        # when mount() reported failure, in case it actually mounted.
        if self.mnt:
            try:
                mounted_now = self.ops.is_mount(self.mnt)
            except Exception as exc:  # noqa: BLE001
                errs.append(f"is_mount {self.mnt} failed: {exc}")
                mounted_now = True
            if mounted_now:
                try:
                    self.ops.umount(self.mnt)
                except Exception as exc:  # noqa: BLE001
                    errs.append(f"umount {self.mnt} failed: {exc}")
                try:
                    still = self.ops.is_mount(self.mnt)
                except Exception as exc:  # noqa: BLE001
                    errs.append(f"is_mount {self.mnt} failed: {exc}")
                    still = True
                if still:
                    leftovers.append(f"MOUNTED {self.mnt} (loop {self.loop}, image {self.image})")
                    # keep BOTH the mountpoint and the loop device
                    self._finish_cleanup(errs, leftovers, suppress)
                    return
            self._mounted = False
        # Phase 2: detach only when confirmed unmounted and the loop still
        # belongs to this exact input.
        if self.loop:
            if self._loop_is_ours():
                try:
                    self.ops.losetup_detach(self.loop)
                    self.loop = None
                except Exception as exc:  # noqa: BLE001
                    errs.append(f"detach {self.loop} failed: {exc}")
                    leftovers.append(f"LOOP {self.loop} (image {self.image})")
            else:
                leftovers.append(f"LOOP {self.loop} NOT detached (ownership unverified)")
        # Phase 3: remove only our own mkdtemp directory, only when it is
        # empty, not a mountpoint and not a symlink.  Never recurse.
        if self.mnt:
            m = self.mnt
            owned = (self._created_dir is not None
                     and realpath(m) == realpath(self._created_dir))
            try:
                mounted = self.ops.is_mount(m)
            except Exception as exc:  # noqa: BLE001
                errs.append(f"is_mount {m} failed: {exc}")
                mounted = True
            if owned and not mounted and not os.path.islink(m):
                try:
                    os.rmdir(m)  # empty directory only; never rmtree
                    self.mnt = None
                except OSError as exc:
                    errs.append(f"rmdir {m} failed: {exc}")
                    leftovers.append(f"DIR {m}")
            elif mounted:
                leftovers.append(f"MOUNTED {m} (kept)")
            else:
                errs.append(f"refusing to remove non-owned/symlink dir {m}")
                leftovers.append(f"DIR {m}")
        self._finish_cleanup(errs, leftovers, suppress)

    def __exit__(self, exc_type, exc, tb) -> bool:
        if exc_type is not None:
            self.close(suppress=True)
            self.report_cleanup(exc)
            return False
        self.close(suppress=False)
        return False


# --------------------------------------------------------------------------- #
# guards for targets
# --------------------------------------------------------------------------- #
def resolve_in_mount(root: str, rel: str, max_links: int = 40) -> str:
    """Resolve rel inside root, treating absolute symlinks as root-relative.

    This never follows a host-absolute symlink out of the mounted tree.
    """
    from collections import deque
    root = realpath(root)
    parts = deque(PurePosixPath(rel).parts)
    cur: list[str] = []
    links = 0
    while parts:
        p = parts.popleft()
        if p in ("", "."):
            continue
        if p == "..":
            require(cur, f"path escapes mount root: {rel}")
            cur.pop()
            continue
        cand = os.path.join(root, *cur, p)
        if os.path.islink(cand):
            links += 1
            require(links <= max_links, f"too many symlinks resolving {rel}")
            tgt = os.readlink(cand)
            if os.path.isabs(tgt):
                cur = []
            # drop the filesystem-root component so an absolute target such as
            # "/etc" becomes mount-relative "etc", never host "/etc"
            parts = deque(x for x in PurePosixPath(tgt).parts if x != "/") + parts
            continue
        cur.append(p)
    final = os.path.join(root, *cur)
    require(inside(final, root), f"resolved path escapes mount: {rel} -> {final}")
    require(realpath(final) == final, f"resolved path still contains a symlink: {final}")
    return final


def entry_id(root: str, rel: str) -> tuple:
    """Identity of a protected file for old/new comparison.

    Read path: resolve every component inside the image root (absolute
    symlinks are image-root-relative, never host paths).  The final component
    is lstat'ed so a symlink such as /boot/uInitrd is compared by its link
    text AND by the content of its mount-relative target (if a regular file).
    """
    pure = PurePosixPath(rel)
    parent_rel = str(pure.parent)
    parent = root if parent_rel in ("", ".") else resolve_in_mount(root, parent_rel)
    full = os.path.join(parent, pure.name)
    require(inside(full, root), f"outside mount: {rel}")
    if os.path.islink(full):
        tgt = os.readlink(full)
        try:
            resolved = resolve_in_mount(root, rel)
        except UpdaterError:
            resolved = None
        content = sha256_file(resolved) if resolved and os.path.isfile(resolved) else None
        return ("LINK", tgt, content)
    require(os.path.isfile(full), f"expected file missing: {rel}")
    require(os.stat(full).st_dev == os.stat(root).st_dev, f"st_dev differs: {rel}")
    return ("FILE", sha256_file(full))


def guard_target(mounted: MountedImage, rel: str, check_mount: bool = True) -> str:
    require(mounted.mnt is not None and mounted.loop is not None, "mount not active")
    pure = PurePosixPath(rel)
    require(not pure.is_absolute() and ".." not in pure.parts, f"illegal relative path: {rel}")
    root = realpath(mounted.mnt)
    mnt_dev = mounted.ops.st_dev(mounted.mnt)
    cur = root
    for part in pure.parts[:-1]:
        cur = os.path.join(cur, part)
        require(not os.path.islink(cur), f"symlinked path component: {cur}")
        require(os.path.isdir(cur), f"missing directory: {cur}")
    target = os.path.join(root, *pure.parts)
    parent = os.path.dirname(target)
    require(realpath(parent) == parent, f"parent path escapes via symlink: {parent}")
    require(inside(parent, root), f"parent outside mount: {parent}")
    require(mounted.ops.st_dev(parent) == mnt_dev, f"parent st_dev differs: {parent}")
    require(not os.path.islink(target), f"target is a symlink: {target}")
    if check_mount:
        # mount must still be ours right now
        src, _, _ = mounted.ops.findmnt(mounted.mnt)
        require(realpath(src) == realpath(mounted.loop), f"mount changed under us: {src}")
    return target


def guarded_existing(mounted: MountedImage, rel: str, check_mount: bool = True) -> str:
    p = guard_target(mounted, rel, check_mount=check_mount)
    require(os.path.isfile(p), f"expected file missing: {rel}")
    return p


# --------------------------------------------------------------------------- #
# deb / control / md5
# --------------------------------------------------------------------------- #
def parse_control(path: str) -> dict[str, str]:
    out: dict[str, str] = {}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if not line.strip():
                break
            if line[0] in " \t":
                continue
            if ":" in line:
                k, v = line.split(":", 1)
                out[k.strip()] = v.strip()
    return out


def parse_md5_table(data: bytes) -> dict[str, str]:
    table: dict[str, str] = {}
    for line in data.decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        m = re.match(r"^([0-9a-fA-F]{32})\s+\*?(.+?)\s*$", line)
        require(m is not None, f"bad md5sums line: {line!r}")
        digest, path = m.group(1).lower(), m.group(2)
        if path.startswith("./"):
            path = path[2:]
        pure = PurePosixPath(path)
        require(not pure.is_absolute() and ".." not in pure.parts,
                f"md5sums path escapes: {path!r}")
        require(path not in table, f"duplicate md5sums entry: {path}")
        table[path] = digest
    return table


@dataclasses.dataclass
class DebPayload:
    root: str
    control: dict[str, str]
    md5sums: dict[str, str]
    md5_raw: bytes


def read_deb(deb: str, work: str, kver: str) -> DebPayload:
    x = os.path.join(work, "deb-root")
    c = os.path.join(work, "deb-ctl")
    os.makedirs(x, exist_ok=True)
    os.makedirs(c, exist_ok=True)
    run_checked(["dpkg-deb", "-x", deb, x], "dpkg-deb -x")
    run_checked(["dpkg-deb", "-e", deb, c], "dpkg-deb -e")
    ctl = parse_control(os.path.join(c, "control"))
    md5path = os.path.join(c, "md5sums")
    require(os.path.isfile(md5path), "deb has no md5sums")
    with open(md5path, "rb") as f:
        raw = f.read()
    return DebPayload(root=x, control=ctl, md5sums=parse_md5_table(raw), md5_raw=raw)


# --------------------------------------------------------------------------- #
# uImage
# --------------------------------------------------------------------------- #
def verify_uimage(path: str, expected_payload_sha: str) -> None:
    import zlib
    size = os.stat(path).st_size
    require(size > 64, "uImage too small")
    with open(path, "rb") as f:
        hdr = f.read(64)
        require(len(hdr) == 64, "short uImage header")
        payload_sha = hashlib.sha256()
        dcrc_calc = 0
        remain = size - 64
        while remain > 0:
            chunk = f.read(min(1 << 20, remain))
            require(chunk, "short read on uImage payload")
            payload_sha.update(chunk)
            dcrc_calc = zlib.crc32(chunk, dcrc_calc)
            remain -= len(chunk)
    require(hdr[:4] == b"\x27\x05\x19\x56", "uImage bad magic")
    hcrc, _ts, dsize, load, entry, dcrc = (
        int.from_bytes(hdr[4:8], "big"), int.from_bytes(hdr[8:12], "big"),
        int.from_bytes(hdr[12:16], "big"), int.from_bytes(hdr[16:20], "big"),
        int.from_bytes(hdr[20:24], "big"), int.from_bytes(hdr[24:28], "big"))
    os_, arch, typ, comp = hdr[28], hdr[29], hdr[30], hdr[31]
    h = bytearray(hdr)
    h[4:8] = b"\x00\x00\x00\x00"
    require(zlib.crc32(bytes(h)) & 0xFFFFFFFF == hcrc, "uImage header CRC mismatch")
    require(dcrc_calc & 0xFFFFFFFF == dcrc, "uImage data CRC mismatch")
    require(dsize == size - 64, "uImage size field mismatch")
    require((load, entry) == (UIMAGE_LOAD, UIMAGE_LOAD),
            f"uImage load/entry {load:#x}/{entry:#x} != {UIMAGE_LOAD:#x}")
    require((os_, arch, typ, comp) == (UIMAGE_OS, UIMAGE_ARCH, UIMAGE_TYPE, UIMAGE_COMP),
            "uImage os/arch/type/comp mismatch")
    require(payload_sha.hexdigest() == expected_payload_sha,
            "uImage payload != expected kernel Image")


# --------------------------------------------------------------------------- #
# config / status
# --------------------------------------------------------------------------- #
@dataclasses.dataclass(frozen=True)
class Config:
    board: str
    newroot: str
    oldroot: str
    image: str
    base_image: str
    expected_base_sha: str
    deb: str
    expected_deb_sha: str
    uimage: str
    expected_uimage_sha: str
    expected_image_sha: str
    expected_config_sha: str
    expected_version: str
    expected_p1_sha: str
    backup_dir: str
    kver: str = KVER_DEFAULT
    partition_index: int = 1
    expected_start_lba: int = 65536
    # opt-in: explicit predecessor version inside the target image (e.g.
    # "1.0.2+ce4" for the acl1 successor).  None keeps the historical
    # CE3 derivation unchanged: expected_version.replace("+ce4", "+ce3").
    expected_base_version: str | None = None
    # opt-in launcher self-update: all three must be given together.  Only
    # LAUNCHER_REL may be written; no tar extraction, no other path.
    expected_old_launcher_sha: str | None = None
    new_launcher_source: str | None = None
    new_launcher_sha: str | None = None
    # opt-in private-shim self-update: all three together; the ONLY target is
    # SHIM_REL (opt/yolov5/cvabi_wrap.so).  The OLD shim must equal the CE4
    # base pin (LAUNCHER_PIN_TABLE[SHIM_REL]); after the explicit update only
    # the shim may differ (new declared sha) — vendor/core/imgproc never.
    expected_old_shim_sha: str | None = None
    new_shim_source: str | None = None
    new_shim_sha: str | None = None

    def fingerprint(self) -> dict:
        return {
            "board": self.board,
            "base_sha": self.expected_base_sha,
            "deb_sha": self.expected_deb_sha,
            "uimage_sha": self.expected_uimage_sha,
            "image_sha": self.expected_image_sha,
            "config_sha": self.expected_config_sha,
            "version": self.expected_version,
            "p1_sha": self.expected_p1_sha,
            "kver": self.kver,
            "base_version": self.expected_base_version,
            "launcher_old_sha": self.expected_old_launcher_sha,
            "launcher_new_sha": self.new_launcher_sha,
            "shim_old_sha": self.expected_old_shim_sha,
            "shim_new_sha": self.new_shim_sha,
        }


def validate_config(cfg: Config) -> None:
    require(cfg.board in ("zero", "a7z"), f"bad board: {cfg.board}")
    require(re.fullmatch(r"[0-9a-f]{64}", cfg.expected_base_sha) is not None, "base sha")
    for name in ("expected_deb_sha", "expected_uimage_sha", "expected_image_sha",
                 "expected_config_sha", "expected_p1_sha"):
        require(re.fullmatch(r"[0-9a-f]{64}", getattr(cfg, name)) is not None,
                f"{name} must be full 64-hex")
    require(valid_version(cfg.expected_version),
            f"unexpected version: {cfg.expected_version}")
    if cfg.expected_base_version is not None:
        require(valid_version(cfg.expected_base_version),
                f"unexpected base version: {cfg.expected_base_version}")
        require(cfg.expected_base_version != cfg.expected_version,
                "base version equals target version")
    if launcher_update_requested(cfg):
        require(all(o is not None for o in
                    (cfg.expected_old_launcher_sha, cfg.new_launcher_source,
                     cfg.new_launcher_sha)),
                "launcher update requires --expected-old-launcher-sha, "
                "--new-launcher-source and --new-launcher-sha together")
        for name in ("expected_old_launcher_sha", "new_launcher_sha"):
            require(re.fullmatch(r"[0-9a-f]{64}", getattr(cfg, name) or "") is not None,
                    f"{name} must be full 64-hex when launcher update is requested")
        require(cfg.expected_old_launcher_sha != cfg.new_launcher_sha,
                "old and new launcher sha are identical: nothing to update")
        require_regular_abs(cfg.new_launcher_source, "new-launcher-source")
    if shim_update_requested(cfg):
        require(all(o is not None for o in
                    (cfg.expected_old_shim_sha, cfg.new_shim_source,
                     cfg.new_shim_sha)),
                "shim update requires --expected-old-shim-sha, "
                "--new-shim-source and --new-shim-sha together")
        for name in ("expected_old_shim_sha", "new_shim_sha"):
            require(re.fullmatch(r"[0-9a-f]{64}", getattr(cfg, name) or "") is not None,
                    f"{name} must be full 64-hex when shim update is requested")
        require(cfg.expected_old_shim_sha != cfg.new_shim_sha,
                "old and new shim sha are identical: nothing to update")
        require(cfg.expected_old_shim_sha == LAUNCHER_PIN_TABLE[SHIM_REL],
                "expected old shim sha != the CE4 base pin for "
                f"{SHIM_REL}: the predecessor image must still carry the "
                "pinned shim")
        require_regular_abs(cfg.new_shim_source, "new-shim-source")
    require_dir_abs(cfg.newroot, "newroot")
    require_dir_abs(cfg.oldroot, "oldroot")
    require_regular_abs(cfg.image, "image", os.path.join(cfg.newroot, "images"))
    require_regular_abs(cfg.base_image, "base_image", os.path.join(cfg.oldroot, "images"))
    require_regular_abs(cfg.deb, "deb")
    require_regular_abs(cfg.uimage, "uimage")
    require_dir_abs(cfg.backup_dir, "backup_dir")
    require(not inside(cfg.backup_dir, cfg.newroot),
            "backup_dir must not live under newroot")
    require(realpath(cfg.newroot) != realpath(cfg.oldroot), "newroot == oldroot")
    require(realpath(cfg.image) != realpath(cfg.base_image), "image == base_image")


# --------------------------------------------------------------------------- #
# core
# --------------------------------------------------------------------------- #
def _load_state(path: str) -> dict | None:
    if not os.path.exists(path):
        return None
    with open(path, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError as exc:
            raise UpdaterError(f"corrupt state file {path}: {exc}") from exc


def _write_state(path: str, state: dict) -> None:
    atomic_write(path, (json.dumps(state, sort_keys=True, indent=2) + "\n").encode())


def _walk_files(root: str, sub: str) -> dict[str, tuple]:
    # Resolve the starting directory inside the mounted image so a usrmerge
    # symlink such as /lib -> usr/lib (or an absolute /lib -> /usr/lib) is
    # interpreted relative to the image root and never follows to the host.
    base = resolve_in_mount(root, sub)
    out: dict[str, tuple] = {}
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames.sort()
        for name in sorted(dirnames):
            p = os.path.join(dirpath, name)
            if os.path.islink(p):
                rel = os.path.relpath(p, root).replace(os.sep, "/")
                out[rel] = ("LINK", os.readlink(p))
        for name in sorted(filenames):
            p = os.path.join(dirpath, name)
            rel = os.path.relpath(p, root).replace(os.sep, "/")
            if os.path.islink(p):
                out[rel] = ("LINK", os.readlink(p))
            else:
                out[rel] = ("FILE", sha256_file(p), os.stat(p).st_mode & 0o777)
    return out


def _status_rewrite(old: bytes, pkg: str, ver: str, isz: str) -> bytes:
    """Rewrite ONLY Version and Installed-Size of exactly one package stanza.

    The real CE3->CE4 transition changes only Version (Installed-Size 51500 is
    identical), so a one-line diff is valid; a two-line diff is also valid when
    the size differs.  Zero changed lines (already updated) is rejected so a
    blind write cannot happen; run() also refuses that state up front.
    """
    require(re.fullmatch(r"[0-9]+", isz) is not None, f"bad Installed-Size {isz!r}")
    lines = old.decode("utf-8", "surrogateescape").splitlines(keepends=True)
    out: list[str] = []
    inb = False
    stanza_count = nv = nis = 0
    for ln in lines:
        if not ln.strip():
            inb = False
            out.append(ln)
            continue
        if ln.startswith("Package:"):
            inb = ln.split(":", 1)[1].strip() == pkg
            if inb:
                stanza_count += 1
        elif inb and ln.startswith("Version:"):
            nv += 1
            out.append(f"Version: {ver}\n")
            continue
        elif inb and ln.startswith("Installed-Size:"):
            nis += 1
            out.append(f"Installed-Size: {isz}\n")
            continue
        out.append(ln)
    require(stanza_count == 1, f"package stanza count {stanza_count} (expected 1)")
    require(nv == 1, f"version field count {nv} (expected 1)")
    require(nis == 1, f"installed-size field count {nis} (expected 1)")
    new = "".join(out).encode("utf-8", "surrogateescape")
    old_l = old.splitlines(keepends=True)
    new_l = new.splitlines(keepends=True)
    require(len(old_l) == len(new_l), "status line count changed")
    diff = [(a, b) for a, b in zip(old_l, new_l) if a != b]
    require(1 <= len(diff) <= 2, f"status diff count {len(diff)} (allowed 1..2)")
    for a, b in diff:
        if a.startswith(b"Version:"):
            require(b == f"Version: {ver}\n".encode("utf-8", "surrogateescape"),
                    f"new Version line is not the exact requested value: {b!r}")
        elif a.startswith(b"Installed-Size:"):
            require(b == f"Installed-Size: {isz}\n".encode("utf-8", "surrogateescape"),
                    f"new Installed-Size line is not the exact requested value: {b!r}")
        else:
            raise UpdaterError(f"unexpected status change: {a!r} -> {b!r}")
    return new


def _verify_md5(mounted: MountedImage, old_mounted: MountedImage, table: dict[str, str],
                old_table: dict[str, str], kver: str) -> list[str]:
    expected = {f"lib/modules/{kver}/{x}" for x in GENERATED_INDEX}
    failures: set[str] = set()
    for rel, want in table.items():
        real = resolve_in_mount(mounted.mnt, rel)
        require(os.path.isfile(real), f"md5 target missing: {rel}")
        got = md5_file(real)
        if got != want:
            failures.add(rel)
    require(failures == expected,
            f"md5 failures {sorted(failures)} != expected generated-index set {sorted(expected)}")
    for rel in sorted(expected):
        new_actual = md5_file(resolve_in_mount(mounted.mnt, rel))
        old_actual = md5_file(resolve_in_mount(old_mounted.mnt, rel))
        require(new_actual == old_actual, f"{rel}: actual content changed old->new")
        require(old_table.get(rel) != old_actual,
                f"{rel}: old table unexpectedly matched actual (amendment precondition)")
    return sorted(failures)


def _package_stanza_version(status_path: str, pkg: str) -> str:
    inb = False
    with open(status_path, "r", encoding="utf-8", errors="replace") as f:
        for ln in f:
            if not ln.strip():
                inb = False
            elif ln.startswith("Package:"):
                inb = ln.split(":", 1)[1].strip() == pkg
            elif inb and ln.startswith("Version:"):
                return ln.split(":", 1)[1].strip()
    raise UpdaterError(f"package {pkg} not found in status")


def _expected_base_version(cfg: Config) -> str:
    if cfg.expected_base_version is not None:
        return cfg.expected_base_version
    return cfg.expected_version.replace("+ce4", "+ce3")


def _read_pinned_bytes(path: str, expected_sha: str, what: str) -> bytes:
    """Read the exact bytes that will be written and pin-verify them BEFORE
    any prepared checkpoint / image write."""
    with open(path, "rb") as f:
        data = f.read()
    require(hashlib.sha256(data).hexdigest() == expected_sha,
            f"new {what} bytes sha != pinned (verified before any write)")
    require(data, f"new {what} source is empty")
    return data


def _verify_shim_prereqs(mounted: MountedImage, cfg: Config) -> dict:
    """Read-only verification of the opt-in private-shim self-update prereqs
    on the mounted TARGET image (no write happens here)."""
    sp = guarded_existing(mounted, SHIM_REL)
    before = sha256_file(sp)
    require(before == cfg.expected_old_shim_sha,
            f"target shim sha {before} != expected old {cfg.expected_old_shim_sha}")
    return {"rel": SHIM_REL, "before": before}


def _verify_pins_after(mounted: MountedImage, cfg: Config) -> dict:
    """Post-update pin re-verification: only the explicitly updated private
    file may deviate from the CE4 base pin table (new declared sha); vendor/
    core/imgproc must be byte-identical to the base pins."""
    pins: dict[str, str] = {}
    for rel, want in LAUNCHER_PIN_TABLE.items():
        expect = cfg.new_shim_sha if (rel == SHIM_REL and
                                      shim_update_requested(cfg)) else want
        real = resolve_in_mount(mounted.mnt, rel)
        require(os.path.isfile(real), f"pin target missing: {rel}")
        got = sha256_file(real)
        require(got == expect, f"pin mismatch after update: {rel}")
        pins[rel] = got
    return pins


def _verify_launcher_prereqs(mounted: MountedImage, cfg: Config) -> dict:
    """Read-only verification of the opt-in launcher self-update prereqs.

    Verifies, on the mounted TARGET image: the existing launcher is a guarded
    regular file matching --expected-old-launcher-sha; the vendor/OpenCV/shim
    files the launcher pins match the pin table (usrmerge-correct read via
    resolve_in_mount, st_dev confined to the mount); and the dpkg status
    version matches the expected base version.  No write happens here.
    """
    lp = guarded_existing(mounted, LAUNCHER_REL)
    before = sha256_file(lp)
    require(before == cfg.expected_old_launcher_sha,
            f"target launcher sha {before} != expected old {cfg.expected_old_launcher_sha}")
    pins: dict[str, str] = {}
    for rel, want in LAUNCHER_PIN_TABLE.items():
        real = resolve_in_mount(mounted.mnt, rel)
        require(os.path.isfile(real), f"pin target missing: {rel}")
        require(mounted.ops.st_dev(real) == mounted.ops.st_dev(mounted.mnt),
                f"pin st_dev differs from mount root: {rel}")
        got = sha256_file(real)
        require(got == want, f"launcher pin mismatch: {rel}")
        pins[rel] = got
    ver = _package_stanza_version(
        guarded_existing(mounted, "var/lib/dpkg/status"), PKG)
    require(ver != cfg.expected_version,
            f"target status already has {ver!r}; refusing blind write")
    require(ver == _expected_base_version(cfg),
            f"target status version {ver!r} is not the expected base version")
    return {"rel": LAUNCHER_REL, "before": before, "pins": pins,
            "target_version_seen": ver}


def run(cfg: Config, ops: Ops, execute: bool) -> dict:
    validate_config(cfg)
    image_sha = sha256_file(cfg.image)
    base_sha = sha256_file(cfg.base_image)
    deb_sha = sha256_file(cfg.deb)
    uimg_sha = sha256_file(cfg.uimage)
    require(base_sha == cfg.expected_base_sha, "base image sha != pinned CE3 value")
    require(deb_sha == cfg.expected_deb_sha, f"deb sha {deb_sha} != pinned")
    require(uimg_sha == cfg.expected_uimage_sha, f"uimage sha {uimg_sha} != pinned")

    start, length = parse_mbr_partition(cfg.image, cfg.partition_index)
    bstart, blen = parse_mbr_partition(cfg.base_image, cfg.partition_index)
    require(start == bstart and length == blen,
            f"image/base partition differ: ({start},{length}) vs ({bstart},{blen})")
    require(start // SECTOR == cfg.expected_start_lba,
            f"partition start LBA {start // SECTOR} != expected {cfg.expected_start_lba}")

    state_path = os.path.join(cfg.backup_dir, "state.json")
    old_state = _load_state(state_path)
    fp = cfg.fingerprint()
    if old_state is not None:
        require(old_state.get("version") == 1, "unknown state version")
        if old_state.get("phase") == "complete":
            require(old_state.get("inputs") == fp,
                    "existing completed state has different inputs; refusing to overwrite")
            require(old_state.get("post_image_sha") == image_sha,
                    f"image sha {image_sha} != completed {old_state.get('post_image_sha')}")
            return {"status": "already-complete", "image_sha": image_sha}
    if image_sha == cfg.expected_base_sha:
        mode = "clean-base"
    else:
        raise UpdaterError(
            f"image sha {image_sha} is neither the pinned clean base nor a completed run")

    if execute:
        ops.check_privileges()
    work = tempfile.mkdtemp(prefix="ce4work-")
    try:
        if launcher_update_requested(cfg):
            # host-side source prereq, verified before anything is mounted
            require(sha256_file(cfg.new_launcher_source) == cfg.new_launcher_sha,
                    "new launcher source sha != pinned")
        if shim_update_requested(cfg):
            require(sha256_file(cfg.new_shim_source) == cfg.new_shim_sha,
                    "new shim source sha != pinned")
        payload = read_deb(cfg.deb, work, cfg.kver)
        require(payload.control.get("Package") == PKG,
                f"deb package {payload.control.get('Package')!r} != {PKG}")
        require(payload.control.get("Architecture") == "arm64", "deb architecture != arm64")
        require(payload.control.get("Version") == cfg.expected_version,
                f"deb version {payload.control.get('Version')!r} != {cfg.expected_version}")
        require_regular_abs(os.path.join(payload.root, f"boot/vmlinux-{cfg.kver}"),
                            "deb vmlinux")
        require(sha256_file(os.path.join(payload.root, f"boot/vmlinux-{cfg.kver}"))
                == cfg.expected_image_sha, "deb Image sha != pinned")
        require(sha256_file(os.path.join(payload.root, f"boot/config-{cfg.kver}"))
                == cfg.expected_config_sha, "deb config sha != pinned")
        smap = os.path.join(payload.root, f"boot/System.map-{cfg.kver}")
        require(os.path.isfile(smap), "deb System.map missing")
        deb_uimage = os.path.join(payload.root, "boot/uImage")
        if os.path.isfile(deb_uimage):
            require(sha256_file(deb_uimage) == cfg.expected_uimage_sha,
                    "deb uImage sha != pinned")
            uimage_src = deb_uimage
        else:
            uimage_src = cfg.uimage
        verify_uimage(uimage_src, cfg.expected_image_sha)

        if not execute:
            # explicit-base-version (with or without private-file opts) and
            # launcher/shim modes: dry-run mounts READ-ONLY and validates the
            # target-side version prereq + launcher/shim pins before any trust
            if (launcher_update_requested(cfg) or shim_update_requested(cfg)
                    or cfg.expected_base_version is not None):
                with MountedImage(ops, cfg.image, start, length, read_only=True) as ro:
                    ver = _package_stanza_version(
                        guarded_existing(ro, "var/lib/dpkg/status"), PKG)
                    require(ver != cfg.expected_version,
                            f"target status already has {ver!r}; refusing blind write")
                    base_expected = _expected_base_version(cfg)
                    if cfg.expected_base_version is None:
                        require(ver == base_expected,
                                f"target status version {ver!r} is not the CE3 version")
                    else:
                        require(ver == base_expected,
                                f"target status version {ver!r} is not the "
                                f"expected base version {base_expected!r}")
                    lres = (_verify_launcher_prereqs(ro, cfg)
                            if launcher_update_requested(cfg) else None)
                    sres = (_verify_shim_prereqs(ro, cfg)
                            if shim_update_requested(cfg) else None)
                result = {"status": "dry-run-ok", "mode": mode, "image_sha": image_sha,
                          "partition": {"start": start, "length": length},
                          "deb": payload.control,
                          "target_version_seen": ver,
                          "uimage": {"source": uimage_src,
                                     "sha256": cfg.expected_uimage_sha}}
                if lres is not None:
                    result["launcher"] = lres
                if sres is not None:
                    result["shim"] = sres
                return result
            return {"status": "dry-run-ok", "mode": mode, "image_sha": image_sha,
                    "partition": {"start": start, "length": length},
                    "deb": payload.control, "uimage": {"source": uimage_src,
                                                       "sha256": cfg.expected_uimage_sha}}

        pre_versions: dict[str, str] = {}
        with MountedImage(ops, cfg.base_image, bstart, blen, read_only=True) as base, \
             MountedImage(ops, cfg.image, start, length, read_only=False) as new:
            require(os.path.isfile(os.path.join(new.mnt, "etc/os-release")),
                    "target mount is empty/foreign (no etc/os-release)")
            require(os.path.isfile(os.path.join(base.mnt, "etc/os-release")),
                    "base mount is empty/foreign (no etc/os-release)")
            for rel in (f"boot/vmlinux-{cfg.kver}", f"boot/System.map-{cfg.kver}",
                        f"boot/config-{cfg.kver}", "boot/uImage",
                        "var/lib/dpkg/status",
                        f"var/lib/dpkg/info/{PKG}.md5sums"):
                guarded_existing(base, rel)
                guarded_existing(new, rel)
            for rel in (x.format(kv=cfg.kver) for x in PROTECTED_BOOT):
                entry_id(base.mnt, rel)
                entry_id(new.mnt, rel)
            pre_versions["new"] = _package_stanza_version(
                guarded_existing(new, "var/lib/dpkg/status"), PKG)
            require(pre_versions["new"] != cfg.expected_version,
                    f"target status already has {pre_versions['new']!r}; refusing blind write")
            base_expected = _expected_base_version(cfg)
            if cfg.expected_base_version is None:
                require(pre_versions["new"] == base_expected,
                        f"target status version {pre_versions['new']!r} is not the CE3 version")
            else:
                require(pre_versions["new"] == base_expected,
                        f"target status version {pre_versions['new']!r} is not the "
                        f"expected base version {base_expected!r}")
            with open(os.path.join(base.mnt,
                                   f"var/lib/dpkg/info/{PKG}.md5sums"), "rb") as f:
                old_table = parse_md5_table(f.read())
            with open(os.path.join(new.mnt,
                                   f"var/lib/dpkg/info/{PKG}.md5sums"), "rb") as f:
                image_table = parse_md5_table(f.read())
            require(image_table == old_table,
                    "target image md5sums table differs from the clean CE3 base")
            protected = [x.format(kv=cfg.kver) for x in PROTECTED_BOOT]
            pre = {"protected": {}, "modules": {}, "dtb": {}}
            for rel in protected:
                b = entry_id(base.mnt, rel)
                n = entry_id(new.mnt, rel)
                require(b == n, f"target is not a clean base copy: {rel} differs")
                pre["protected"][rel] = b
            pre["modules"] = _walk_files(base.mnt, f"lib/modules/{cfg.kver}")
            require(_walk_files(new.mnt, f"lib/modules/{cfg.kver}") == pre["modules"],
                    "target is not a clean base copy: modules tree differs")
            pre["dtb"] = _walk_files(base.mnt, f"boot/dtb-{cfg.kver}")
            require(_walk_files(new.mnt, f"boot/dtb-{cfg.kver}") == pre["dtb"],
                    "target is not a clean base copy: DTB tree differs")
            # static md5 consistency of the CURRENT image, before any write:
            # exactly the six generated indices may pre-exist as mismatches
            _verify_md5(new, base, image_table, old_table, cfg.kver)
            launcher_info: dict | None = None
            launcher_bytes: bytes | None = None
            if launcher_update_requested(cfg):
                launcher_info = _verify_launcher_prereqs(new, cfg)
                launcher_bytes = _read_pinned_bytes(
                    cfg.new_launcher_source, cfg.new_launcher_sha, "launcher")
            shim_info: dict | None = None
            shim_bytes: bytes | None = None
            if shim_update_requested(cfg):
                shim_info = _verify_shim_prereqs(new, cfg)
                shim_bytes = _read_pinned_bytes(
                    cfg.new_shim_source, cfg.new_shim_sha, "shim")
            _write_state(state_path, {"version": 1, "phase": "prepared",
                                      "inputs": fp, "mode": mode,
                                      "pre": pre, "pre_version": pre_versions["new"]})

            # Compute the new status bytes and validate every input BEFORE any
            # image write, so a status error cannot leave partial boot updates.
            old_ver = pre_versions["new"]
            require(old_ver != cfg.expected_version,
                    f"target status already has {old_ver}; refusing blind write")
            isz = payload.control.get("Installed-Size")
            require(isz is not None, "deb Installed-Size missing")
            status_path = guard_target(new, "var/lib/dpkg/status")
            with open(status_path, "rb") as f:
                old_status = f.read()
            new_status = _status_rewrite(old_status, PKG, cfg.expected_version, isz)
            require(parse_md5_table(payload.md5_raw) == payload.md5sums,
                    "deb md5sums copy mismatch")
            # ---- writes (guarded immediately before each) ----
            writes = [
                (f"boot/vmlinux-{cfg.kver}", os.path.join(payload.root, f"boot/vmlinux-{cfg.kver}")),
                (f"boot/System.map-{cfg.kver}", smap),
                (f"boot/config-{cfg.kver}", os.path.join(payload.root, f"boot/config-{cfg.kver}")),
                ("boot/uImage", uimage_src),
                (f"var/lib/dpkg/info/{PKG}.md5sums", None),  # raw bytes below
            ]
            for rel, src in writes:
                target = guard_target(new, rel)
                if src is None:
                    atomic_write(target, payload.md5_raw)
                else:
                    atomic_copy(src, target)
            atomic_write(guard_target(new, "var/lib/dpkg/status"), new_status)
            if launcher_bytes is not None:
                # opt-in launcher self-update: single guarded file, atomic,
                # 0755, no md5 table rewrite (not dpkg-managed)
                atomic_write(guard_target(new, LAUNCHER_REL), launcher_bytes, mode=0o755)
            if shim_bytes is not None:
                # opt-in private-shim self-update: single guarded file,
                # atomic, 0755; only this one file may deviate from the base
                # pin table afterwards (new declared sha)
                atomic_write(guard_target(new, SHIM_REL), shim_bytes, mode=0o755)

            # ---- post verification ----
            verify_uimage(guarded_existing(new, "boot/uImage"), cfg.expected_image_sha)
            require(_package_stanza_version(status_path, PKG) == cfg.expected_version,
                    "status version mismatch after write")
            if launcher_info is not None:
                lpost = guarded_existing(new, LAUNCHER_REL)
                require(sha256_file(lpost) == cfg.new_launcher_sha,
                        "launcher post-write sha mismatch")
                require(stat.S_IMODE(os.stat(lpost).st_mode) == 0o755,
                        "launcher post-write mode != 0755")
                launcher_info["after"] = cfg.new_launcher_sha
                # explicit before/after invariance: the pinned vendor/OpenCV/
                # shim files must match the pin table (shim row = new declared
                # sha when the shim itself was explicitly updated)
                launcher_info["pins_after"] = _verify_pins_after(new, cfg)
            if shim_info is not None:
                spost = guarded_existing(new, SHIM_REL)
                require(sha256_file(spost) == cfg.new_shim_sha,
                        "shim post-write sha mismatch")
                require(stat.S_IMODE(os.stat(spost).st_mode) == 0o755,
                        "shim post-write mode != 0755")
                shim_info["after"] = cfg.new_shim_sha
                shim_info["pins_after"] = _verify_pins_after(new, cfg)
            new_table = parse_md5_table(payload.md5_raw)
            md5_failures = _verify_md5(new, base, new_table, old_table, cfg.kver)

            for rel, want in pre["protected"].items():
                got = entry_id(new.mnt, rel)
                require(got == want, f"protected file changed: {rel}")
            require(_walk_files(new.mnt, f"lib/modules/{cfg.kver}") == pre["modules"],
                    "modules tree changed")
            require(_walk_files(new.mnt, f"boot/dtb-{cfg.kver}") == pre["dtb"],
                    "DTB tree changed")
            p1 = None
            with open(os.path.join(new.mnt, f"lib/modules/{cfg.kver}/modules.dep"),
                      "r", encoding="utf-8", errors="replace") as dep:
                for line in dep:
                    if "pvrsrvkm" in line:
                        p1 = line.split(":", 1)[0]
                        break
            require(p1 is not None, "pvrsrvkm missing from modules.dep")
            # READ path: /lib may be a usrmerge symlink (lib -> usr/lib).
            # Resolve it inside the mounted image (absolute symlinks are
            # interpreted relative to the image root, never the host) and then
            # prove it is a regular file on the mount's st_dev.  The WRITE
            # guards above stay strict (no symlink components).
            p1_rel = f"lib/modules/{cfg.kver}/{p1}"
            p1_real = resolve_in_mount(new.mnt, p1_rel)
            require(os.path.isfile(p1_real),
                    f"P1 is not a regular file after mount-root resolution: {p1_rel}")
            require(new.ops.st_dev(p1_real) == new.ops.st_dev(new.mnt),
                    f"P1 st_dev differs from mount root: {p1_rel}")
            require(sha256_file(p1_real) == cfg.expected_p1_sha,
                    "P1 sha != pinned")

        post_sha = sha256_file(cfg.image)
        require(post_sha != cfg.expected_base_sha, "image did not change")
        sidecar = cfg.image + ".sha"
        atomic_write(sidecar, f"{post_sha}  {os.path.basename(cfg.image)}\n".encode())
        _write_state(state_path, {"version": 1, "phase": "complete", "inputs": fp,
                                  "mode": mode, "pre_version": pre_versions["new"],
                                  "post_image_sha": post_sha,
                                  "md5_generated_index_failures": md5_failures,
                                  "p1_depmod_path": p1,
                                  "launcher": launcher_info,
                                  "shim": shim_info})
        return {"status": "complete", "mode": mode, "post_image_sha": post_sha,
                "sidecar": sidecar, "md5_failures": md5_failures,
                "p1_depmod_path": p1, "launcher": launcher_info,
                "shim": shim_info}
    finally:
        try:
            work_mounted = ops.is_mount(work)
        except Exception:  # noqa: BLE001
            work_mounted = True
        if work_mounted:
            print(f"CE4-UPDATER-CLEANUP-LEFTOVER: WORKDIR {work} (mountpoint kept)",
                  file=sys.stderr)
        else:
            shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Fail-closed CE4 image kernel updater")
    ap.add_argument("--board", required=True, choices=("zero", "a7z"))
    ap.add_argument("--newroot", required=True)
    ap.add_argument("--oldroot", required=True)
    ap.add_argument("--image", required=True)
    ap.add_argument("--base-image", required=True)
    ap.add_argument("--expected-base-sha", required=True)
    ap.add_argument("--deb", required=True)
    ap.add_argument("--expected-deb-sha", required=True)
    ap.add_argument("--uimage", required=True)
    ap.add_argument("--expected-uimage-sha", required=True)
    ap.add_argument("--expected-image-sha", required=True)
    ap.add_argument("--expected-config-sha", required=True)
    ap.add_argument("--expected-version", required=True)
    ap.add_argument("--expected-p1-sha", required=True)
    ap.add_argument("--backup-dir", required=True)
    ap.add_argument("--kver", default=KVER_DEFAULT)
    ap.add_argument("--partition", dest="partition_index", type=int, default=1)
    ap.add_argument("--expected-start-lba", type=int, default=65536)
    ap.add_argument("--expected-base-version", default=None,
                    help="opt-in explicit predecessor version in the target "
                         "(default: historical CE3 derivation unchanged)")
    ap.add_argument("--expected-old-launcher-sha", default=None,
                    help="opt-in launcher update: required current sha of "
                         "opt/yolov5/yolo-launch.sh (all three launcher opts together)")
    ap.add_argument("--new-launcher-source", default=None,
                    help="opt-in launcher update: host file with the new launcher bytes")
    ap.add_argument("--new-launcher-sha", default=None,
                    help="opt-in launcher update: sha256 the new launcher source must have")
    ap.add_argument("--expected-old-shim-sha", default=None,
                    help="opt-in private-shim update: required current sha of "
                         "opt/yolov5/cvabi_wrap.so (all three shim opts together; "
                         "must equal the CE4 base pin)")
    ap.add_argument("--new-shim-source", default=None,
                    help="opt-in private-shim update: host file with the new shim bytes")
    ap.add_argument("--new-shim-sha", default=None,
                    help="opt-in private-shim update: sha256 the new shim source must have")
    ap.add_argument("--execute", action="store_true",
                    help="actually mount and write (default: static preflight only)")
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = Config(**{k: v for k, v in vars(args).items() if k != "execute"})
    try:
        result = run(cfg, Ops(), args.execute)
    except UpdaterError as exc:
        print(f"CE4-UPDATER-FAIL: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
