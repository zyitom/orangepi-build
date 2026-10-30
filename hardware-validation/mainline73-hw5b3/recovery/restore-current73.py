#!/usr/bin/python3
"""Select the snapshotted7.3 stack for the next ordinary boot; no live unload/reset."""
from pathlib import Path
import hashlib,json,subprocess,os,sys,shutil
R=Path('/usr/local/lib/rk3588-hw5b3');D=R/'accepted73'
assert hashlib.sha256((D/'manifest.json').read_bytes()).hexdigest()=='95f8d85324dffc3d4ca725131a57f25d4d34e2ca294bc4c52d1a602ae9ac9288'
m=json.loads((D/'manifest.json').read_text());assert subprocess.check_output(['findmnt','-no','UUID','/'],text=True).strip()==m['root_uuid']
def matches(p,row,metadata=False):
 try:
  if 'symlink' in row:return p.is_symlink() and os.readlink(p)==row['symlink']
  if p.is_symlink() or not p.is_file():return False
  st=p.stat();return st.st_size==row['bytes'] and hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256'] and (not metadata or (st.st_mode&0o7777,st.st_uid,st.st_gid)==(row['mode'],row['uid'],row['gid']))
 except FileNotFoundError:return False
for row in m['restore_files']:
 assert row['path'].startswith('/') and '..' not in Path(row['path']).parts
 assert matches(D/row['path'].lstrip('/'),row),row['path']
if '--check-only' in sys.argv:print('CURRENT73_COMPLETE_SNAPSHOT_VERIFIED',len(m['restore_files']),m['bytes']);sys.exit(0)
for timer in ['rk3588-hw5b3-trial.timer','rk3588-hw5-trial.timer','rk3588-rtc14-trial.timer']:
 subprocess.run(['systemctl','disable','--now',timer],check=False,stdout=subprocess.DEVNULL)
restored=[]
for row in m['restore_files']:
 p=Path(row['path']);q=D/row['path'].lstrip('/')
 if matches(p,row,True):continue
 p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name('.'+p.name+'.hw5b3-restore-tmp');assert not tmp.exists() and not tmp.is_symlink(),str(tmp)
 if 'symlink' in row:tmp.symlink_to(row['symlink']);os.lchown(tmp,row['uid'],row['gid'])
 else:shutil.copy2(q,tmp);os.chmod(tmp,row['mode']);os.chown(tmp,row['uid'],row['gid'])
 os.replace(tmp,p);assert matches(p,row,True),str(p);restored.append(str(p))
for name,target in m['boot_links'].items():
 p=Path('/boot')/name;tmp=p.with_name('.'+name+'.hw5b3-next');assert not tmp.exists() and not tmp.is_symlink();tmp.symlink_to(target);os.replace(tmp,p)
subprocess.run(['systemctl','daemon-reload'],check=True);subprocess.run(['systemctl','enable','rk3588-hw5b3.service'],check=True)
os.sync();print(json.dumps({'result':'CURRENT73_SELECTED_FOR_NEXT_ORDINARY_BOOT_NO_HOT_UNLOAD','restored_files':restored,'kernel_release':m['kernel_release'],'uts_version':m['uts_version']}))
