#!/usr/bin/python3
from pathlib import Path
import hashlib,json,subprocess,shutil,os,sys
R=Path('/usr/local/lib/rk3588-all-drivers-hw4');D=R/'current13'
assert subprocess.check_output(['findmnt','-no','UUID','/'],text=True).strip()=='dfc3fd05-53e0-4724-acd2-4dfebce826f3'
assert hashlib.sha256((D/'manifest.json').read_bytes()).hexdigest()=='4cbe6389eeecf07bc43e9ef336f191a980840a593a627ece1cac21ccd8b312a4'
m=json.loads((D/'manifest.json').read_text())
for row in m['restore_files']+m['validate_in_place']:
 p=(D/row['path'].lstrip('/')) if row in m['restore_files'] else Path(row['path'])
 if 'symlink' in row:assert p.is_symlink() and os.readlink(p)==row['symlink'],str(p)
 else:assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'],str(p)
subprocess.run(['/usr/local/lib/rk3588-rknn-hw4/restore-accepted-rknn.sh','--check-only'],check=True)
if '--check-only' in sys.argv:
 print('CURRENT13_RECOVERY_VERIFIED',len(m['restore_files']),len(m['validate_in_place']));sys.exit(0)
subprocess.run(['/usr/local/lib/rk3588-rknn-hw4/restore-accepted-rknn.sh'],check=True)
for row in m['restore_files']:
 p=Path(row['path']);q=D/row['path'].lstrip('/')
 if p.is_symlink() or 'symlink' in row:
  p.unlink(missing_ok=True)
 if 'symlink' in row:p.symlink_to(row['symlink'])
 else:shutil.copy2(q,p)
for link,target in [('Image','vmlinuz-6.12.114-hw4-rknn13'),('dtb','dtb-6.12.114-hw4-rknn13'),('uInitrd','uInitrd-6.12.114-hw4-gpufw-current')]:
 p=Path('/boot')/link;p.unlink(missing_ok=True);p.symlink_to(target)
subprocess.run(['systemctl','disable','--now','rk3588-hw5-trial.timer'],check=False)
subprocess.run(['systemctl','disable','rk3588-hw5.service'],check=False)
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['depmod','6.12.114-hw4'],check=True)
os.sync()
print('CURRENT13_SELECTED_FOR_NEXT_ORDINARY_BOOT_NO_HOT_UNLOAD')
