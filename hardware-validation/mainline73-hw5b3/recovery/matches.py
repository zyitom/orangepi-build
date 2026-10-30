#!/usr/bin/python3
from pathlib import Path
import hashlib,json,subprocess,os
R=Path('/usr/local/lib/rk3588-hw5b3')
assert hashlib.sha256((R/'manifest.json').read_bytes()).hexdigest()=='dc23712744bcd1ea4f3de35bd680da63db122dc94d51fb9a59d7a86a48b0b9c5'
m=json.loads((R/'manifest.json').read_text())
assert os.uname().release==m['kernel_release'] and os.uname().version==m['uts_version']
assert subprocess.check_output(['findmnt','-no','UUID','/'],text=True).strip()=='dfc3fd05-53e0-4724-acd2-4dfebce826f3'
for name,target in [('Image','vmlinuz-7.3.0-hw5b'),('dtb','dtb-7.3.0-hw5b'),('uInitrd','uInitrd-7.3.0-hw5b')]:assert os.readlink('/boot/'+name)==target
for p,h in m['boot_files'].items():assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==h,p
for row in m['external_modules']:assert hashlib.sha256(Path('/'+row['file']).read_bytes()).hexdigest()==row['sha256'],row
assert not Path('/sys/module/rocket').exists() and not Path('/dev/accel/accel0').exists()
assert (Path('/sys/firmware/devicetree/base/npu@fdab0000/compatible').read_bytes().rstrip(b'\0'))==b'rockchip,rk3588-rknpu'
print('HW5B3_EXACT_PROFILE_MATCH')
