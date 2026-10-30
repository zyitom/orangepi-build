#!/usr/bin/python3
from pathlib import Path
import hashlib,json,subprocess,sys,shutil,os
D=Path('/usr/local/lib/rk3588-rtc14/accepted14')
assert hashlib.sha256((D/'manifest.json').read_bytes()).hexdigest()=='986354e5351a3a4ad343d81032ae9e2d2c91b7cce9b4f37218e330bc8409aec9'
m=json.loads((D/'manifest.json').read_text())
assert subprocess.check_output(['findmnt','-no','UUID','/'],text=True).strip()=='dfc3fd05-53e0-4724-acd2-4dfebce826f3'
for row in m['restore_files']+m['validate_in_place']:
 p=D/row['path'].lstrip('/') if row in m['restore_files'] else Path(row['path'])
 assert hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'],str(p)
subprocess.run([m['base_recovery'],'--check-only'],check=True)
if '--check-only' in sys.argv:print('CURRENT14_COMPLETE_RECOVERY_VERIFIED');sys.exit(0)
subprocess.run(['systemctl','disable','--now','rk3588-hw5b3-trial.timer'],check=False)
subprocess.run(['systemctl','disable','rk3588-hw5b3.service'],check=False)
subprocess.run([m['base_recovery']],check=True)
for row in m['restore_files']:shutil.copy2(D/row['path'].lstrip('/'),row['path'])
p=Path('/boot/Image');p.unlink();p.symlink_to('vmlinuz-6.12.114-hw4-rtc14')
subprocess.run(['systemctl','daemon-reload'],check=True);os.sync()
print('CURRENT14_SELECTED_FOR_NEXT_ORDINARY_BOOT_NO_HOT_UNLOAD')
