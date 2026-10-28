#!/usr/bin/env python3
"""Logic tests for ce4_image_updater.py using stubbed mount/loop operations.

These tests exercise the fail-closed control flow only.  They do NOT mount a
real loop device and therefore do not prove real mount behaviour; that is the
exec lane's reviewed step.
"""

import contextlib
import dataclasses
import hashlib
import importlib.util
import os
import shutil
import struct
import sys
import io
import json
import tempfile
import unittest
import zlib
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("upd", os.path.join(HERE, "ce4_image_updater.py"))
upd = importlib.util.module_from_spec(spec)
sys.modules["upd"] = upd
spec.loader.exec_module(upd)

KV = upd.KVER_DEFAULT
PKG = upd.PKG


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def md5(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def write(p: str, data: bytes) -> None:
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)


def snapshot(root: str) -> dict:
    out = {}
    for dirpath, _, files in os.walk(root):
        for name in files:
            p = os.path.join(dirpath, name)
            if os.path.islink(p):
                out[os.path.relpath(p, root)] = "LINK:" + os.readlink(p)
                continue
            with open(p, "rb") as f:
                out[os.path.relpath(p, root)] = sha(f.read())
    return out



def to_usrmerge(root: str, link_target: str = "usr/lib") -> None:
    """Move lib/modules to usr/lib/modules and replace /lib with a symlink."""
    os.makedirs(os.path.join(root, "usr/lib"), exist_ok=True)
    shutil.move(os.path.join(root, "lib/modules"), os.path.join(root, "usr/lib/modules"))
    os.rmdir(os.path.join(root, "lib"))
    os.symlink(link_target, os.path.join(root, "lib"))

def make_image(path: str, start_lba: int, sectors: int) -> None:
    mbr = bytearray(512)
    mbr[510:512] = b"\x55\xaa"
    e = bytearray(16)
    e[0] = 0
    e[4] = 0x83
    struct.pack_into("<II", e, 8, start_lba, sectors)
    mbr[446:462] = e
    total = (start_lba + sectors) * 512
    with open(path, "wb") as f:
        f.write(mbr)
        f.seek(total - 1)
        f.write(b"\0")


def make_uimage(payload: bytes, load=0x41000000, name=b"Linux kernel") -> bytes:
    hdr = bytearray(struct.pack(">IIIIIIIBBBB", 0x27051956, 0, 0, len(payload),
                                load, load, 0, 5, 2, 2, 0) + name.ljust(32, b"\0"))
    struct.pack_into(">I", hdr, 24, zlib.crc32(payload) & 0xFFFFFFFF)
    hdr[4:8] = b"\0\0\0\0"
    struct.pack_into(">I", hdr, 4, zlib.crc32(bytes(hdr)) & 0xFFFFFFFF)
    return bytes(hdr) + payload


class FakeOps(upd.Ops):
    def __init__(self, roots):
        self.roots = roots          # image path -> fake root dir
        self.next = 0
        self.loops = {}
        self.mounts = {}
        self.fail_mount = False
        self.fail_umount = False
        self.bad_backfile = False
        self.same_dev = False
        self.umount_log = []        # (ro, snapshot)
        self.created_mnts = []
        self.hooks = []             # callables run on each findmnt

    def losetup_attach(self, image, offset, sizelimit, read_only):
        self.next += 1
        loop = f"/dev/loop{300 + self.next}"
        self.loops[loop] = dict(image=image, offset=offset, sizelimit=sizelimit,
                                ro=read_only, root=self.roots[image])
        return loop

    def losetup_detach(self, loop):
        self.loops.pop(loop, None)

    def mount(self, loop, mnt, read_only):
        if self.fail_mount:
            raise upd.UpdaterError("fake mount failure")
        info = self.loops[loop]
        shutil.copytree(info["root"], mnt, dirs_exist_ok=True, symlinks=True)
        self.mounts[mnt] = loop
        self.created_mnts.append(mnt)

    def umount(self, mnt):
        if self.fail_umount:
            raise upd.UpdaterError("fake umount failure")
        loop = self.mounts.pop(mnt)
        info = self.loops[loop]
        self.umount_log.append((info["ro"], snapshot(mnt)))
        if not info["ro"]:
            saved = info["root"] + ".mounted"
            shutil.rmtree(saved, ignore_errors=True)
            shutil.copytree(mnt, saved, symlinks=True)
            with open(info["image"], "ab") as f:
                f.write(b"X")  # simulate the block-level image change
        # emulate a real unmount: the mountpoint becomes empty
        for name in os.listdir(mnt):
            p = os.path.join(mnt, name)
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.unlink(p)

    def findmnt(self, mnt):
        if mnt not in self.mounts:
            raise upd.UpdaterError("fake findmnt: not mounted")
        loop = self.mounts[mnt]
        for h in self.hooks:
            h(mnt)
        return loop, "ext4", "ro,noload" if self.loops[loop]["ro"] else "rw"

    def loop_backfile(self, loop):
        info = self.loops[loop]
        return ("/nowhere/other.img" if self.bad_backfile else info["image"],
                info["offset"], info["sizelimit"])

    def check_privileges(self):
        pass  # tests never mount for real

    def is_mount(self, mnt):
        return mnt in self.mounts

    def st_dev(self, path):
        if self.same_dev:
            return 8000
        for m in self.mounts:
            if path == m or path.startswith(m + os.sep):
                return 9000
        return 8000


class Fixture:
    def __init__(self, tmp):
        self.tmp = tmp
        self.start_lba = 8
        self.sectors = 64
        self.newroot = os.path.join(tmp, "newroot")
        self.oldroot = os.path.join(tmp, "oldroot")
        os.makedirs(os.path.join(self.newroot, "images"))
        os.makedirs(os.path.join(self.oldroot, "images"))
        self.base_img = os.path.join(self.oldroot, "images", "base.img")
        self.new_img = os.path.join(self.newroot, "images", "ce4.img")
        make_image(self.base_img, self.start_lba, self.sectors)
        shutil.copyfile(self.base_img, self.new_img)
        self.base_sha = upd.sha256_file(self.base_img)

        self.new_vmlinux = b"NEW-IMAGE-PAYLOAD" * 64
        self.old_vmlinux = b"OLD-IMAGE-PAYLOAD" * 64
        self.new_smap = b"NEW-SYSTEM-MAP\n" * 8
        self.new_config = b"CONFIG_X=y\n" * 4
        self.old_config = b"CONFIG_OLD=y\n" * 4
        self.new_uimage = make_uimage(self.new_vmlinux)

        self.old_root = os.path.join(tmp, "fakefs-old")
        self.new_root = os.path.join(tmp, "fakefs-new")
        self._populate(self.old_root, old=True)
        self._populate(self.new_root, old=True)
        self.deb_root = os.path.join(tmp, "debroot")
        write(os.path.join(self.deb_root, f"boot/vmlinux-{KV}"), self.new_vmlinux)
        write(os.path.join(self.deb_root, f"boot/System.map-{KV}"), self.new_smap)
        write(os.path.join(self.deb_root, f"boot/config-{KV}"), self.new_config)

        self.backup = os.path.join(tmp, "backup")
        os.makedirs(self.backup)
        self.uimage_file = os.path.join(tmp, "ce4-uimage.bin")
        write(self.uimage_file, self.new_uimage)
        self.cfg = upd.Config(
            board="zero", newroot=self.newroot, oldroot=self.oldroot,
            image=self.new_img, base_image=self.base_img,
            expected_base_sha=self.base_sha,
            deb=os.path.join(tmp, "kernel.deb"),
            expected_deb_sha=sha(b"fake-deb"),
            uimage=self.uimage_file, expected_uimage_sha=sha(self.new_uimage),
            expected_image_sha=sha(self.new_vmlinux),
            expected_config_sha=sha(self.new_config),
            expected_version="1.0.2+ce4", expected_p1_sha=sha(b"P1-KO"),
            backup_dir=self.backup, kver=KV, partition_index=1,
            expected_start_lba=self.start_lba)
        write(self.cfg.deb, b"fake-deb")

    def _table(self, new: bool) -> dict:
        table = {}
        table[f"boot/vmlinux-{KV}"] = md5(self.new_vmlinux if new else self.old_vmlinux)
        table[f"boot/config-{KV}"] = md5(self.new_config if new else self.old_config)
        table[f"boot/System.map-{KV}"] = md5(self.new_smap if new else b"OLD-MAP\n")
        table[f"lib/modules/{KV}/kernel/foo.ko"] = md5(b"FOO-KO")
        table[f"lib/modules/{KV}/extra/pvrsrvkm.ko"] = md5(b"P1-KO")
        table["usr/share/doc/ce-test/NOTE"] = md5(b"NOTE")
        for name in upd.GENERATED_INDEX:
            table[f"lib/modules/{KV}/{name}"] = "0" * 32  # pre-existing mismatch
        return table

    def _populate(self, root, old: bool):
        write(os.path.join(root, "etc/os-release"), b"ID=ubuntu\n")
        write(os.path.join(root, f"boot/vmlinux-{KV}"), self.old_vmlinux)
        write(os.path.join(root, f"boot/config-{KV}"), self.old_config)
        write(os.path.join(root, f"boot/System.map-{KV}"), b"OLD-MAP\n")
        write(os.path.join(root, "boot/uImage"), b"OLD-UIMAGE")
        write(os.path.join(root, f"boot/uInitrd-{KV}"), b"UINITRD2")
        os.symlink(f"uInitrd-{KV}", os.path.join(root, "boot/uInitrd"))  # real-image layout
        write(os.path.join(root, f"boot/initrd.img-{KV}"), b"INITRD")
        write(os.path.join(root, "boot/boot.scr"), b"BOOTSCR")
        write(os.path.join(root, "boot/boot.cmd"), b"BOOTCMD")
        write(os.path.join(root, "boot/orangepiEnv.txt"), b"ENV\n")
        write(os.path.join(root, "boot/boot.bmp"), b"BMP")
        write(os.path.join(root, f"boot/dtb-{KV}/allwinner/board.dtb"), b"DTB")
        write(os.path.join(root, f"boot/dtb-{KV}/allwinner/overlay/o.dtbo"), b"DTBO")
        write(os.path.join(root, f"lib/modules/{KV}/modules.dep"),
              f"extra/pvrsrvkm.ko: kernel/foo.ko\n".encode())
        for name in ("modules.dep.bin", "modules.alias", "modules.alias.bin",
                     "modules.symbols", "modules.symbols.bin"):
            write(os.path.join(root, f"lib/modules/{KV}/{name}"), b"IDX-" + name.encode())
        write(os.path.join(root, f"lib/modules/{KV}/kernel/foo.ko"), b"FOO-KO")
        write(os.path.join(root, f"lib/modules/{KV}/extra/pvrsrvkm.ko"), b"P1-KO")
        write(os.path.join(root, f"usr/src/linux-headers-{KV}/Makefile"), b"hdrs")
        os.symlink(f"/usr/src/linux-headers-{KV}", os.path.join(root, f"lib/modules/{KV}/build"))
        write(os.path.join(root, "usr/share/doc/ce-test/NOTE"), b"NOTE")
        write(os.path.join(root, "var/lib/dpkg/status"),
              b"Package: other\nStatus: install ok installed\nVersion: 9\n\n"
              b"Package: " + PKG.encode() + b"\nStatus: install ok installed\n"
              b"Version: 1.0.2+ce3\nInstalled-Size: 100\nDescription: kernel\n\n")
        old_table = self._table(False)
        write(os.path.join(root, f"var/lib/dpkg/info/{PKG}.md5sums"),
              "".join(f"{v}  {k}\n" for k, v in old_table.items()).encode())
        write(os.path.join(root, f"var/lib/dpkg/info/{PKG}.list"), b"list\n")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp(prefix="ce4-test-")
        self.fx = Fixture(self.tmpdir)
        self.ops = FakeOps({self.fx.base_img: self.fx.old_root,
                            self.fx.new_img: self.fx.new_root})
        self._orig_read_deb = upd.read_deb
        fx = self.fx

        self.deb_control = {"Package": PKG, "Architecture": "arm64",
                            "Version": "1.0.2+ce4", "Installed-Size": "200"}

        def fake_read_deb(deb, work, kver):
            table = fx._table(True)
            raw = "".join(f"{v}  {k}\n" for k, v in table.items()).encode()
            return upd.DebPayload(root=fx.deb_root, control=dict(self.deb_control),
                                  md5sums=table, md5_raw=raw)
        upd.read_deb = fake_read_deb

    def tearDown(self):
        upd.read_deb = self._orig_read_deb
        self.force_cleanup()
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def force_cleanup(self):
        self.ops.mounts.clear()
        self.ops.loops.clear()
        for m in self.ops.created_mnts:
            shutil.rmtree(m, ignore_errors=True)

    def assert_no_writes(self):
        # every mount that was created must still equal its source tree
        for ro, snap in self.ops.umount_log:
            if not ro:
                self.assertEqual(snap, snapshot(self.fx.new_root))
        self.assertFalse(os.path.exists(os.path.join(self.fx.backup, "state.json")))

    def expect_fail(self, needle=None):
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(self.fx.cfg, self.ops, execute=True)
        if needle:
            self.assertIn(needle, str(cm.exception))
        return str(cm.exception)


class TestPositive(Base):
    def test_positive_and_resume(self):
        res = upd.run(self.fx.cfg, self.ops, execute=True)
        self.assertEqual(res["status"], "complete")
        self.assertEqual(res["md5_failures"], sorted(
            f"lib/modules/{KV}/{n}" for n in upd.GENERATED_INDEX))
        new = self.fx.new_root + ".mounted"
        self.assertEqual(Path(new, f"boot/vmlinux-{KV}").read_bytes(), self.fx.new_vmlinux)
        self.assertEqual(Path(new, f"boot/config-{KV}").read_bytes(), self.fx.new_config)
        self.assertEqual(Path(new, "boot/uImage").read_bytes(), self.fx.new_uimage)
        status = Path(new, "var/lib/dpkg/status").read_bytes()
        self.assertIn(b"Version: 1.0.2+ce4\n", status)
        self.assertIn(b"Installed-Size: 200\n", status)
        self.assertIn(b"Version: 9\n", status)  # other package untouched
        self.assertTrue(os.path.exists(self.fx.new_img + ".sha"))
        st = json.loads(Path(self.fx.backup, "state.json").read_text())
        self.assertEqual(st["phase"], "complete")
        # resume is recognised and writes nothing
        before = snapshot(new)
        res2 = upd.run(self.fx.cfg, self.ops, execute=True)
        self.assertEqual(res2["status"], "already-complete")
        self.assertEqual(snapshot(new), before)

    def test_dry_run_no_mount(self):
        res = upd.run(self.fx.cfg, self.ops, execute=False)
        self.assertEqual(res["status"], "dry-run-ok")
        self.assertEqual(self.ops.mounts, {})


class TestNegatives(Base):
    def test_mount_failure(self):
        self.ops.fail_mount = True
        self.expect_fail("fake mount failure")
        self.assertFalse(os.path.exists(os.path.join(self.fx.backup, "state.json")))
        self.assertEqual(snapshot(self.fx.new_root), snapshot(self.fx.old_root))

    def test_empty_root(self):
        os.unlink(os.path.join(self.fx.new_root, "etc/os-release"))
        self.expect_fail("empty/foreign")
        self.assert_no_writes()

    def test_same_st_dev_as_host(self):
        self.ops.same_dev = True
        self.expect_fail("st_dev equals host root")
        self.assert_no_writes()

    def test_wrong_loop_backfile(self):
        self.ops.bad_backfile = True
        self.expect_fail("back-file")
        self.assert_no_writes()

    def test_symlinked_component(self):
        outside = os.path.join(self.tmpdir, "outside")
        os.makedirs(outside)
        shutil.rmtree(os.path.join(self.fx.new_root, "boot"))
        os.symlink(outside, os.path.join(self.fx.new_root, "boot"))
        self.expect_fail("symlinked path component")
        self.assert_no_writes()

    def test_static_md5_mismatch(self):
        write(os.path.join(self.fx.new_root, "usr/share/doc/ce-test/NOTE"), b"TAMPER")
        self.expect_fail("md5 failures")
        self.assert_no_writes()

    def test_md5_not_exactly_six(self):
        # make one of the six match in BOTH tables -> failures become five
        for root in (self.fx.old_root, self.fx.new_root):
            p = os.path.join(root, f"var/lib/dpkg/info/{PKG}.md5sums")
            data = Path(p).read_bytes().replace(
                b"00000000000000000000000000000000  lib/modules/" + KV.encode()
                + b"/modules.dep\n",
                (md5(b"extra/pvrsrvkm.ko: kernel/foo.ko\n") + "  lib/modules/" + KV + "/modules.dep\n").encode())
            Path(p).write_bytes(data)
        self.expect_fail("!= expected generated-index set")
        self.assert_no_writes()

    def test_non_whitelist_change(self):
        write(os.path.join(self.fx.new_root, "boot/boot.bmp"), b"PWNED")
        self.expect_fail("not a clean base copy")
        self.assert_no_writes()

    def test_image_symlink_rejected(self):
        link = os.path.join(self.fx.newroot, "images", "link.img")
        os.symlink(self.fx.new_img, link)
        cfg = dataclasses.replace(self.fx.cfg, image=link)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("symlink", str(cm.exception))

    def test_image_outside_newroot(self):
        cfg = dataclasses.replace(self.fx.cfg, image=self.fx.uimage_file)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("not under", str(cm.exception))

    def test_wrong_status_version(self):
        p = os.path.join(self.fx.new_root, "var/lib/dpkg/status")
        data = Path(p).read_bytes().replace(b"Version: 1.0.2+ce3", b"Version: 1.0.2+ce9")
        Path(p).write_bytes(data)
        self.expect_fail("is not the CE3 version")
        self.assert_no_writes()

    def test_bad_uimage(self):
        bad = bytearray(self.fx.new_uimage)
        bad[20] ^= 0xFF  # entry point
        write(self.fx.uimage_file, bytes(bad))
        cfg = dataclasses.replace(self.fx.cfg,
                                  expected_uimage_sha=sha(bytes(bad)))
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("uImage", str(cm.exception))


    def test_partition_start_mismatch(self):
        cfg = dataclasses.replace(self.fx.cfg, expected_start_lba=65536)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("partition start LBA", str(cm.exception))

    def test_deb_version_mismatch(self):
        orig = upd.read_deb
        def bad(deb, work, kver):
            p = orig(deb, work, kver)
            p.control["Version"] = "1.0.2+ce9"
            return p
        upd.read_deb = bad
        try:
            with self.assertRaises(upd.UpdaterError) as cm:
                upd.run(self.fx.cfg, self.ops, execute=False)
            self.assertIn("deb version", str(cm.exception))
        finally:
            upd.read_deb = orig

    def test_deb_image_mismatch(self):
        cfg = dataclasses.replace(self.fx.cfg, expected_image_sha="2" * 64)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("deb Image sha", str(cm.exception))

    def test_target_not_clean_and_no_state(self):
        with open(self.fx.new_img, "ab") as f:
            f.write(b"Z")
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(self.fx.cfg, self.ops, execute=True)
        self.assertIn("neither the pinned clean base", str(cm.exception))

    def test_status_rewrite_rejects_duplicate_stanza(self):
        data = (b"Package: " + PKG.encode() + b"\nVersion: 1.0.2+ce3\n\n"
                b"Package: " + PKG.encode() + b"\nVersion: 1.0.2+ce3\nInstalled-Size: 1\n")
        with self.assertRaises(upd.UpdaterError):
            upd._status_rewrite(data, PKG, "1.0.2+ce4", "2")

    def test_cleanup_does_not_mask_primary_error(self):
        class BadOps(FakeOps):
            def umount(self, mnt):
                raise upd.UpdaterError("cleanup boom")
        ops = BadOps({self.fx.base_img: self.fx.old_root, self.fx.new_img: self.fx.new_root})
        os.unlink(os.path.join(self.fx.new_root, "etc/os-release"))
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(self.fx.cfg, ops, execute=True)
        self.assertIn("empty/foreign", str(cm.exception))  # not "cleanup boom"

    def test_umount_failure_keeps_mount_loop_and_dir(self):
        self.ops.fail_umount = True
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(self.fx.cfg, self.ops, execute=True)
        msg = str(cm.exception)
        self.assertIn("cleanup failed", msg)
        self.assertIn("MOUNTED", msg)
        # mount mapping, loop and directory must all survive
        self.assertTrue(self.ops.mounts)
        self.assertTrue(self.ops.loops)
        mnt = next(iter(self.ops.mounts))
        self.assertTrue(os.path.isdir(mnt))
        self.assertTrue(os.path.exists(os.path.join(mnt, "etc/os-release")))

    def test_primary_error_with_umount_failure_is_reported_not_masked(self):
        self.ops.fail_umount = True
        os.unlink(os.path.join(self.fx.new_root, "etc/os-release"))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(upd.UpdaterError) as cm:
                upd.run(self.fx.cfg, self.ops, execute=True)
        self.assertIn("empty/foreign", str(cm.exception))       # primary preserved
        self.assertIn("CE4-UPDATER-CLEANUP-LEFTOVER: MOUNTED", err.getvalue())
        self.assertTrue(self.ops.mounts)
        self.assertTrue(self.ops.loops)

    def test_normal_cleanup_removes_only_empty_owned_dir(self):
        upd.run(self.fx.cfg, self.ops, execute=True)
        self.assertEqual(self.ops.mounts, {})
        self.assertEqual(self.ops.loops, {})
        for m in self.ops.created_mnts:
            self.assertFalse(os.path.exists(m))

    def test_status_same_size_only_version_changes(self):
        p = os.path.join(self.fx.new_root, "var/lib/dpkg/status")
        old = Path(p).read_bytes().replace(b"Installed-Size: 100", b"Installed-Size: 51500")
        Path(p).write_bytes(old)
        old_base = os.path.join(self.fx.old_root, "var/lib/dpkg/status")
        Path(old_base).write_bytes(Path(old_base).read_bytes().replace(
            b"Installed-Size: 100", b"Installed-Size: 51500"))
        self.deb_control["Installed-Size"] = "51500"
        res = upd.run(self.fx.cfg, self.ops, execute=True)
        self.assertEqual(res["status"], "complete")
        mounted = self.fx.new_root + ".mounted"
        new = Path(mounted, "var/lib/dpkg/status").read_bytes()
        self.assertIn(b"Version: 1.0.2+ce4\n", new)
        self.assertIn(b"Installed-Size: 51500\n", new)
        old_l = old.splitlines(keepends=True)
        new_l = new.splitlines(keepends=True)
        self.assertEqual(len(old_l), len(new_l))
        diff = [(a, b) for a, b in zip(old_l, new_l) if a != b]
        self.assertEqual(diff, [(b"Version: 1.0.2+ce3\n", b"Version: 1.0.2+ce4\n")])

    def test_status_missing_installed_size(self):
        data = (b"Package: " + PKG.encode() + b"\nVersion: 1.0.2+ce3\n\n")
        with self.assertRaises(upd.UpdaterError):
            upd._status_rewrite(data, PKG, "1.0.2+ce4", "1")

    def test_status_duplicate_version_field(self):
        data = (b"Package: " + PKG.encode() + b"\nVersion: 1.0.2+ce3\n"
                b"Version: 1.0.2+ce3\nInstalled-Size: 1\n")
        with self.assertRaises(upd.UpdaterError):
            upd._status_rewrite(data, PKG, "1.0.2+ce4", "1")

    def test_status_no_change_rejected(self):
        data = (b"Package: " + PKG.encode() + b"\nVersion: 1.0.2+ce4\n"
                b"Installed-Size: 5\n")
        with self.assertRaises(upd.UpdaterError):
            upd._status_rewrite(data, PKG, "1.0.2+ce4", "5")

    def test_target_already_new_version_refused(self):
        p = os.path.join(self.fx.new_root, "var/lib/dpkg/status")
        Path(p).write_bytes(Path(p).read_bytes().replace(
            b"Version: 1.0.2+ce3", b"Version: 1.0.2+ce4"))
        self.expect_fail("refusing blind write")
        self.assert_no_writes()

    def test_usrmerge_relative_lib_full_run(self):
        # real A7Z layout: /lib -> usr/lib (relative); modules live in usr/lib
        for root in (self.fx.old_root, self.fx.new_root):
            to_usrmerge(root, "usr/lib")
        res = upd.run(self.fx.cfg, self.ops, execute=True)
        self.assertEqual(res["status"], "complete")
        mounted = self.fx.new_root + ".mounted"
        p1 = os.path.join(mounted, f"usr/lib/modules/{KV}/extra/pvrsrvkm.ko")
        self.assertEqual(Path(p1).read_bytes(), b"P1-KO")

    def test_absolute_lib_symlink_is_mount_relative_not_host(self):
        root = os.path.join(self.tmpdir, "usrmerge-unit")
        write(os.path.join(root, "etc/ce4sentinel"), b"MOUNT-ROOT-CONTENT")
        os.symlink("/etc", os.path.join(root, "lib"))
        resolved = upd.resolve_in_mount(root, "lib/ce4sentinel")
        self.assertEqual(resolved, os.path.join(root, "etc/ce4sentinel"))
        self.assertEqual(Path(resolved).read_bytes(), b"MOUNT-ROOT-CONTENT")
        # the host absolute path must not be what we read
        self.assertFalse(os.path.exists("/etc/ce4sentinel"))
        walked = upd.resolve_in_mount(root, "lib/modules")
        self.assertTrue(walked.startswith(os.path.join(root, "etc")))

    def test_absolute_lib_symlink_full_run_fails_before_writes(self):
        # /lib -> /etc (absolute host-looking): resolution is mount-relative,
        # so the module tree is not found and the run fails before any write
        to_usrmerge(self.fx.new_root, "/etc")
        self.expect_fail("")
        self.assert_no_writes()

    def test_cli_maps_partition(self):
        ns = upd.build_parser().parse_args([
            "--board", "zero", "--newroot", "/n", "--oldroot", "/o",
            "--image", "/n/images/i.img", "--base-image", "/o/images/b.img",
            "--expected-base-sha", "0" * 64, "--deb", "/d.deb",
            "--expected-deb-sha", "1" * 64, "--uimage", "/u.bin",
            "--expected-uimage-sha", "2" * 64, "--expected-image-sha", "3" * 64,
            "--expected-config-sha", "4" * 64, "--expected-version", "1.0.2+ce4",
            "--expected-p1-sha", "5" * 64, "--backup-dir", "/b"])
        self.assertEqual(ns.partition_index, 1)
        cfg = upd.Config(**{k: v for k, v in vars(ns).items() if k != "execute"})
        self.assertEqual(cfg.partition_index, 1)

    def test_completed_state_with_other_inputs(self):
        upd.run(self.fx.cfg, self.ops, execute=True)
        cfg = dataclasses.replace(self.fx.cfg, expected_p1_sha="1" * 64)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=True)
        self.assertIn("different inputs", str(cm.exception))


class TestLauncherAndVersions(Base):
    """ACL/NPU successor extension: version whitelist, opt-in base version,
    opt-in launcher self-update.  All mount ops stay stubbed (FakeOps)."""

    OLD_LAUNCHER = b"OLD-LAUNCHER-SCRIPT\n"
    NEW_LAUNCHER = b"#!/bin/bash\nNEW-LAUNCHER-SCRIPT\n"
    NEW_SHIM = b"\x7fELF-NEW-SHIM-BYTES"   # ELF-magic placeholder (arch check is exec-side)

    def setUp(self):
        super().setUp()
        self._orig_pins = dict(upd.LAUNCHER_PIN_TABLE)
        # fake pin contents hashed to the values the table will require
        self.pin_contents = {
            "opt/yolov5/yolov5": b"FAKE-VENDOR-EXE",
            "opt/yolov5/cvabi_wrap.so": b"FAKE-SHIM-SO",
            "lib/libopencv_core.so.4.5": b"FAKE-CORE",
            "lib/libopencv_imgproc.so.4.5": b"FAKE-IMGPROC",
        }
        upd.LAUNCHER_PIN_TABLE.clear()
        upd.LAUNCHER_PIN_TABLE.update(
            {rel: sha(data) for rel, data in self.pin_contents.items()})
        self.launcher_src = os.path.join(self.tmpdir, "new-launcher.sh")
        write(self.launcher_src, self.NEW_LAUNCHER)
        self.shim_src = os.path.join(self.tmpdir, "new-shim.so")
        write(self.shim_src, self.NEW_SHIM)

    def tearDown(self):
        upd.LAUNCHER_PIN_TABLE.clear()
        upd.LAUNCHER_PIN_TABLE.update(self._orig_pins)
        super().tearDown()

    def _setup_acl_state(self, launcher: bool):
        """successor-run precondition: ce4 status in BOTH trees, pin files in
        BOTH trees, optional old launcher in BOTH trees"""
        for root in (self.fx.old_root, self.fx.new_root):
            p = os.path.join(root, "var/lib/dpkg/status")
            Path(p).write_bytes(Path(p).read_bytes().replace(
                b"Version: 1.0.2+ce3", b"Version: 1.0.2+ce4"))
            for rel, data in self.pin_contents.items():
                write(os.path.join(root, rel), data)
            if launcher:
                write(os.path.join(root, "opt/yolov5/yolo-launch.sh"),
                      self.OLD_LAUNCHER)
        self.deb_control["Version"] = "1.0.2+ce4.acl1"

    def acl_cfg(self, launcher: bool):
        # successor run: clean 1.0.2+ce4 image copy -> 1.0.2+ce4.acl1
        self._setup_acl_state(launcher)
        return dataclasses.replace(
            self.fx.cfg, expected_version="1.0.2+ce4.acl1",
            expected_base_version="1.0.2+ce4",
            expected_old_launcher_sha=sha(self.OLD_LAUNCHER) if launcher else None,
            new_launcher_source=self.launcher_src if launcher else None,
            new_launcher_sha=sha(self.NEW_LAUNCHER) if launcher else None)

    def test_acl1_launcher_success(self):
        cfg = self.acl_cfg(launcher=True)
        res = upd.run(cfg, self.ops, execute=True)
        self.assertEqual(res["status"], "complete")
        new = self.fx.new_root + ".mounted"
        lp = os.path.join(new, "opt/yolov5/yolo-launch.sh")
        self.assertEqual(Path(lp).read_bytes(), self.NEW_LAUNCHER)
        self.assertEqual(os.stat(lp).st_mode & 0o777, 0o755)
        status = Path(new, "var/lib/dpkg/status").read_bytes()
        self.assertIn(b"Version: 1.0.2+ce4.acl1\n", status)
        self.assertNotIn(b"Version: 1.0.2+ce4\n", status.replace(
            b"Version: 1.0.2+ce4.acl1\n", b""))
        st = json.loads(Path(self.fx.backup, "state.json").read_text())
        self.assertEqual(st["launcher"]["before"], sha(self.OLD_LAUNCHER))
        self.assertEqual(st["launcher"]["after"], sha(self.NEW_LAUNCHER))
        self.assertEqual(st["launcher"]["rel"], "opt/yolov5/yolo-launch.sh")
        self.assertEqual(st["launcher"]["pins"],
                         upd.LAUNCHER_PIN_TABLE)
        self.assertEqual(st["inputs"]["base_version"], "1.0.2+ce4")

    def test_acl1_dry_run_verifies_target(self):
        cfg = self.acl_cfg(launcher=True)
        res = upd.run(cfg, self.ops, execute=False)
        self.assertEqual(res["status"], "dry-run-ok")
        self.assertEqual(res["launcher"]["before"], sha(self.OLD_LAUNCHER))
        self.assertEqual(res["launcher"]["target_version_seen"], "1.0.2+ce4")
        self.assertEqual(self.ops.mounts, {})   # read-only mount fully cleaned
        self.assert_no_writes()

    def test_acl1_version_only_success(self):
        cfg = self.acl_cfg(launcher=False)
        res = upd.run(cfg, self.ops, execute=True)
        self.assertEqual(res["status"], "complete")
        new = self.fx.new_root + ".mounted"
        self.assertIn(b"Version: 1.0.2+ce4.acl1\n",
                      Path(new, "var/lib/dpkg/status").read_bytes())
        self.assertIsNone(res["launcher"])

    def test_version_whitelist_rejects(self):
        for bad in ("1.0.2+ce9", "1.0.2+ce4.acl", "1.0.2+ce4.aclX",
                    "1.0.2+ce5", "1.0.2+ce4acl1"):
            cfg = dataclasses.replace(self.fx.cfg, expected_version=bad)
            with self.assertRaises(upd.UpdaterError) as cm:
                upd.run(cfg, self.ops, execute=False)
            self.assertIn("unexpected version", str(cm.exception))
        self.assert_no_writes()

    def test_base_version_mismatch(self):
        cfg = self.acl_cfg(launcher=False)
        cfg = dataclasses.replace(cfg, expected_base_version="1.0.2+ce4.acl9")
        self.expect_fail_for(cfg, "not the expected base version")
        self.assert_no_writes()

    def test_default_derivation_still_ce3_message(self):
        # opt-in absent: wrong target version must still fail with the
        # historical CE3-derivation message (old behaviour unchanged)
        p = os.path.join(self.fx.new_root, "var/lib/dpkg/status")
        Path(p).write_bytes(Path(p).read_bytes().replace(
            b"Version: 1.0.2+ce3", b"Version: 1.0.2+ce9"))
        self.expect_fail_for(self.fx.cfg, "is not the CE3 version")
        self.assert_no_writes()

    def test_launcher_pin_mismatch(self):
        cfg = self.acl_cfg(launcher=True)
        upd.LAUNCHER_PIN_TABLE["opt/yolov5/cvabi_wrap.so"] = "f" * 64
        self.expect_fail_for(cfg, "launcher pin mismatch: opt/yolov5/cvabi_wrap.so")
        self.assert_no_writes()

    def test_launcher_target_symlink_rejected(self):
        cfg = self.acl_cfg(launcher=True)
        os.unlink(os.path.join(self.fx.new_root, "opt/yolov5/yolo-launch.sh"))
        os.symlink("/etc/passwd", os.path.join(self.fx.new_root, "opt/yolov5/yolo-launch.sh"))
        self.expect_fail_for(cfg, "target is a symlink")
        self.assert_no_writes()

    def test_launcher_old_sha_mismatch(self):
        cfg = self.acl_cfg(launcher=True)
        cfg = dataclasses.replace(cfg, expected_old_launcher_sha="e" * 64)
        self.expect_fail_for(cfg, "target launcher sha")
        self.assert_no_writes()

    def test_launcher_source_sha_mismatch(self):
        cfg = self.acl_cfg(launcher=True)
        cfg = dataclasses.replace(cfg, new_launcher_sha="d" * 64)
        self.expect_fail_for(cfg, "new launcher source sha != pinned")
        self.assert_no_writes()

    def test_launcher_opts_partial_rejected(self):
        cfg = dataclasses.replace(self.fx.cfg,
                                  expected_old_launcher_sha="a" * 64)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("together", str(cm.exception))

    def test_expect_fail_for(self):  # helper sanity: success cfg passes itself
        cfg = self.acl_cfg(launcher=True)
        res = upd.run(cfg, self.ops, execute=True)
        self.assertEqual(res["status"], "complete")

    def test_launcher_source_mutated_after_preflight(self):
        # pre-mount preflight hashes the source OK; a mutation before the
        # in-mount read must fail on the BYTES hash BEFORE any boot/status
        # write (no reliance on post-write rejection)
        cfg = self.acl_cfg(launcher=True)
        mutated = set()

        def mutate_on_first_mount(mnt):
            if mnt not in mutated:
                mutated.add(mnt)
                write(self.launcher_src, b"TAMPERED-LAUNCHER\n")
        self.ops.hooks.append(mutate_on_first_mount)
        self.expect_fail_for(cfg, "new launcher bytes sha != pinned")
        # no prepared state, no image-tree mutation
        self.assertFalse(os.path.exists(os.path.join(self.fx.backup, "state.json")))
        self.assertEqual(snapshot(self.fx.new_root), snapshot(self.fx.old_root))

    def test_dryrun_wrong_base_version_no_launcher(self):
        # explicit base version is validated even when launcher opts are absent
        cfg = self.acl_cfg(launcher=False)
        cfg = dataclasses.replace(cfg, expected_base_version="1.0.2+ce4.acl9")
        before_img = upd.sha256_file(self.fx.new_img)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("not the expected base version", str(cm.exception))
        self.assertEqual(upd.sha256_file(self.fx.new_img), before_img)
        self.assertEqual(self.ops.mounts, {})
        self.assertFalse(os.path.exists(os.path.join(self.fx.backup, "state.json")))

    def test_dryrun_status_symlink_rejected_launcher_mode(self):
        cfg = self._cfg_launcher()
        lp = os.path.join(self.fx.new_root, "var/lib/dpkg/status")
        os.unlink(lp)
        os.symlink("/etc/passwd", lp)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("target is a symlink", str(cm.exception))
        self.assertEqual(self.ops.mounts, {})
        self.assert_no_writes()

    def test_dryrun_status_symlink_rejected_base_version_only(self):
        cfg = self._cfg_base_only()
        lp = os.path.join(self.fx.new_root, "var/lib/dpkg/status")
        os.unlink(lp)
        os.symlink("/etc/passwd", lp)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("target is a symlink", str(cm.exception))
        self.assertEqual(self.ops.mounts, {})
        self.assert_no_writes()

    def _cfg_launcher(self):
        self._setup_acl_state(launcher=True)
        return dataclasses.replace(
            self.fx.cfg, expected_version="1.0.2+ce4.acl1",
            expected_base_version="1.0.2+ce4",
            expected_old_launcher_sha=sha(self.OLD_LAUNCHER),
            new_launcher_source=self.launcher_src,
            new_launcher_sha=sha(self.NEW_LAUNCHER))

    def _cfg_base_only(self):
        self._setup_acl_state(launcher=False)
        return dataclasses.replace(self.fx.cfg, expected_version="1.0.2+ce4.acl1",
                                   expected_base_version="1.0.2+ce4")

    def _cfg_shim(self, launcher=False):
        self._setup_acl_state(launcher=launcher)
        return dataclasses.replace(
            self._cfg_launcher() if launcher else self._cfg_base_only(),
            expected_old_shim_sha=upd.LAUNCHER_PIN_TABLE["opt/yolov5/cvabi_wrap.so"],
            new_shim_source=self.shim_src,
            new_shim_sha=sha(self.NEW_SHIM))

    def test_acl2_shim_success(self):
        cfg = self._cfg_shim(launcher=False)
        res = upd.run(cfg, self.ops, execute=True)
        self.assertEqual(res["status"], "complete")
        new = self.fx.new_root + ".mounted"
        sp = os.path.join(new, "opt/yolov5/cvabi_wrap.so")
        self.assertEqual(Path(sp).read_bytes(), self.NEW_SHIM)
        self.assertEqual(os.stat(sp).st_mode & 0o777, 0o755)
        # vendor/core/imgproc immutable; shim = new declared sha
        self.assertEqual(Path(new, "opt/yolov5/yolov5").read_bytes(), b"FAKE-VENDOR-EXE")
        self.assertEqual(Path(new, "lib/libopencv_core.so.4.5").read_bytes(), b"FAKE-CORE")
        self.assertEqual(Path(new, "lib/libopencv_imgproc.so.4.5").read_bytes(), b"FAKE-IMGPROC")
        st = json.loads(Path(self.fx.backup, "state.json").read_text())
        self.assertEqual(st["shim"]["before"], upd.LAUNCHER_PIN_TABLE["opt/yolov5/cvabi_wrap.so"])
        self.assertEqual(st["shim"]["after"], sha(self.NEW_SHIM))
        self.assertEqual(st["shim"]["pins_after"]["opt/yolov5/cvabi_wrap.so"], sha(self.NEW_SHIM))
        self.assertEqual(st["shim"]["pins_after"]["opt/yolov5/yolov5"],
                         upd.LAUNCHER_PIN_TABLE["opt/yolov5/yolov5"])
        self.assertEqual(st["inputs"]["shim_old_sha"],
                         upd.LAUNCHER_PIN_TABLE["opt/yolov5/cvabi_wrap.so"])

    def test_shim_and_launcher_combo_success(self):
        cfg = self._cfg_shim(launcher=True)
        res = upd.run(cfg, self.ops, execute=True)
        self.assertEqual(res["status"], "complete")
        new = self.fx.new_root + ".mounted"
        self.assertEqual(Path(new, "opt/yolov5/yolo-launch.sh").read_bytes(), self.NEW_LAUNCHER)
        self.assertEqual(Path(new, "opt/yolov5/cvabi_wrap.so").read_bytes(), self.NEW_SHIM)
        st = json.loads(Path(self.fx.backup, "state.json").read_text())
        self.assertEqual(st["launcher"]["after"], sha(self.NEW_LAUNCHER))
        self.assertEqual(st["shim"]["after"], sha(self.NEW_SHIM))
        self.assertEqual(st["launcher"]["pins_after"]["opt/yolov5/cvabi_wrap.so"],
                         sha(self.NEW_SHIM))

    def test_shim_dryrun_readonly(self):
        cfg = self._cfg_shim(launcher=False)
        res = upd.run(cfg, self.ops, execute=False)
        self.assertEqual(res["status"], "dry-run-ok")
        self.assertEqual(res["shim"]["before"],
                         upd.LAUNCHER_PIN_TABLE["opt/yolov5/cvabi_wrap.so"])
        self.assertEqual(res["target_version_seen"], "1.0.2+ce4")
        self.assertEqual(self.ops.mounts, {})
        self.assert_no_writes()

    def test_shim_partial_args_rejected(self):
        cfg = dataclasses.replace(self._cfg_base_only(),
                                  expected_old_shim_sha="a" * 64)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("together", str(cm.exception))

    def test_shim_old_sha_mismatch(self):
        # old-sha option still equals the base pin, but the TARGET file content
        # was altered -> prereq must fail on the target read
        cfg = self._cfg_shim(launcher=False)
        write(os.path.join(self.fx.new_root, "opt/yolov5/cvabi_wrap.so"),
              b"TAMPERED-OLD-SHIM")
        self.expect_fail_for(cfg, "target shim sha")
        self.assert_no_writes()

    def test_shim_old_not_base_pin_rejected(self):
        cfg = self._cfg_shim(launcher=False)
        cfg = dataclasses.replace(cfg, expected_old_shim_sha="c" * 64)
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=False)
        self.assertIn("CE4 base pin", str(cm.exception))

    def test_shim_target_symlink_rejected(self):
        cfg = self._cfg_shim(launcher=False)
        sp = os.path.join(self.fx.new_root, "opt/yolov5/cvabi_wrap.so")
        os.unlink(sp)
        os.symlink("/etc/passwd", sp)
        self.expect_fail_for(cfg, "target is a symlink")
        self.assert_no_writes()

    def test_shim_source_sha_mismatch(self):
        cfg = self._cfg_shim(launcher=False)
        cfg = dataclasses.replace(cfg, new_shim_sha="d" * 64)
        # pre-mount host preflight must reject before any mount
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=True)
        self.assertIn("new shim source sha != pinned", str(cm.exception))
        self.assertEqual(self.ops.mounts, {})

    def test_shim_mutated_after_preflight(self):
        cfg = self._cfg_shim(launcher=False)
        mutated = set()

        def mutate_on_first_mount(mnt):
            if mnt not in mutated:
                mutated.add(mnt)
                write(self.shim_src, b"TAMPERED-SHIM")
        self.ops.hooks.append(mutate_on_first_mount)
        self.expect_fail_for(cfg, "new shim bytes sha != pinned")
        self.assertFalse(os.path.exists(os.path.join(self.fx.backup, "state.json")))
        self.assertEqual(snapshot(self.fx.new_root), snapshot(self.fx.old_root))

    # helper on this class only
    def expect_fail_for(self, cfg, needle):
        with self.assertRaises(upd.UpdaterError) as cm:
            upd.run(cfg, self.ops, execute=True)
        if needle:
            self.assertIn(needle, str(cm.exception))
        return str(cm.exception)


if __name__ == "__main__":
    unittest.main(verbosity=2)
