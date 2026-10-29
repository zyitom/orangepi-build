#!/usr/bin/env python3
"""Package a GPADC-only fix for the verified Zero3W acl4 kernel.

Run on Orin after building the module against the existing acl4 tree. Does
not install, load modules, modify a kernel tree, or update a disk image.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

KERNEL = '6.6.98-rt58-sun60iw2'
CONFIG_SHA = '706361e65a699be7f6ed34d90cafdaf66917cf1db271b3de4ef5cc3cffbf0aad'
SYMVERS_SHA = 'a16912d3ee0d98b9801b5b56c019aa1ef5bb828d0d55c79a17879b109074eab6'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--module', type=Path, required=True)
    p.add_argument('--kernel-tree', type=Path, required=True)
    p.add_argument('--patch', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    args.output = args.output.resolve()
    if args.output.exists():
        p.error('output already exists; preserve it and choose a new name')
    if sha(args.kernel_tree / '.config') != CONFIG_SHA:
        p.error('kernel config does not match audited acl4')
    if sha(args.kernel_tree / 'Module.symvers') != SYMVERS_SHA:
        p.error('Module.symvers does not match audited acl4')
    def modinfo(field):
        return subprocess.check_output(['modinfo', '-F', field, str(args.module)],
                                       text=True).strip()
    if modinfo('name') != 'sunxi_gpadc' or modinfo('vermagic').split()[0] != KERNEL:
        p.error('not a sunxi_gpadc module for the audited kernel')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='gpadc-package-', dir=args.output.parent) as temp:
        root = Path(temp)
        module = root / 'lib/modules' / KERNEL / 'updates/a733-gpadc-pm-fix/sunxi_gpadc.ko'
        module.parent.mkdir(parents=True)
        module.write_bytes(args.module.read_bytes())
        doc = root / 'usr/share/doc/a733-gpadc-pm-fix'
        doc.mkdir(parents=True)
        (doc / '0043-gpadc.patch').write_bytes(args.patch.read_bytes())
        info = dict(kernel=KERNEL, base_package='linux-image-current-sun60iw2',
                    base_version='1.0.2+ce4.acl4', module_sha256=sha(args.module),
                    patch_sha256=sha(args.patch), config_sha256=CONFIG_SHA,
                    symvers_sha256=SYMVERS_SHA, srcversion=modinfo('srcversion'),
                    vermagic=modinfo('vermagic'), scope='GPADC module only; kernel Image/SCP unchanged')
        (doc / 'build-info.json').write_text(json.dumps(info, indent=2) + '\n')
        (doc / 'README').write_text(
            'Fix: preserve runtime-suspended GPADC register backup across system sleep.\n'
            'Requires exact acl4 kernel package; compiled on Orin arm64, max 4 jobs.\n'
            'The original kernel/bsp/drivers/gpadc/sunxi_gpadc.ko is preserved.\n'
            'Installing updates depmod only; running code changes after a deliberate\n'
            'modprobe -r sunxi_gpadc followed by modprobe sunxi_gpadc, or normal reboot.\n'
            'Rollback: remove a733-gpadc-pm-fix and reload GPADC when unused.\n'
            'This is a project BSP fix, not a Canonical release.\n')
        control = root / 'DEBIAN'
        control.mkdir()
        (control / 'control').write_text(
            'Package: a733-gpadc-pm-fix\nVersion: 1.0.0+acl4.1\nArchitecture: arm64\n'
            'Maintainer: Local A733 build\nSection: kernel\nPriority: optional\n'
            'Depends: linux-image-current-sun60iw2 (= 1.0.2+ce4.acl4), kmod\n'
            'Description: A733 GPADC runtime/system suspend state fix\n'
            ' Preserves the original module and installs an updates override for acl4.\n')
        for name in ('postinst', 'postrm'):
            script = control / name
            script.write_text('#!/bin/sh\nset -e\n'
                              'if [ -d /lib/modules/' + KERNEL + ' ]; then\n'
                              '    depmod -a ' + KERNEL + '\nfi\nexit 0\n')
            script.chmod(0o755)
        files = sorted(x for x in root.rglob('*') if x.is_file() and control not in x.parents)
        (control / 'md5sums').write_text(''.join(
            hashlib.md5(f.read_bytes()).hexdigest() + '  ' + str(f.relative_to(root)) + '\n'
            for f in files))
        subprocess.run(['dpkg-deb', '--root-owner-group', '--build', str(root), str(args.output)],
                       check=True)
        print(json.dumps(dict(package=str(args.output), sha256=sha(args.output), **info), indent=2))


if __name__ == '__main__':
    main()
