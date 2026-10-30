from pathlib import Path
import json,hashlib,os,shutil,subprocess,stat
R=Path('/usr/local/lib/rk3588-hw5b3');D=R/'accepted73';assert not D.exists();D.mkdir();subprocess.run([str(R/'matches.py')],check=True)
m=json.loads((R/'manifest.json').read_text());paths={r['path'] for r in m['files']}|set(m['boot_files'])
for r in m['files']:assert hashlib.sha256(Path(r['path']).read_bytes()).hexdigest()==r['sha256'],r['path']
for p in R.glob('*'):
 if p.name in ['manifest.json','matches.py','start.py','boot-guard.sh']:paths.add(str(p))
for pat in ['/usr/local/bin/with-*','/etc/systemd/system/rk3588-*.service','/etc/systemd/system/rk3588-*.timer','/etc/modprobe.d/*.conf']:
 paths.update(str(p) for p in Path('/').glob(pat.lstrip('/')) if p.is_file() or p.is_symlink())
base=json.loads(Path('/usr/local/lib/rk3588-all-drivers-hw4/current13/manifest.json').read_text());paths.update(r['path'] for r in base['restore_files'] if not r['path'].endswith('.ko'))
for p in ['/lib/firmware/arm/mali/arch10.8/mali_csffw.bin','/etc/modules','/etc/modules-load.d/modules.conf','/boot/orangepiEnv.txt','/boot/armbianEnv.txt','/boot/extlinux/extlinux.conf']:
 if Path(p).exists() or Path(p).is_symlink():paths.add(p)
prefixes=['mesa26-iso/usr','rusticl26-iso/usr','rusticl26-iso/etc','rga1106-iso/lib','rknn250-iso/lib','rknn250-iso/python','npu-python-iso','mpp-7916-iso/lib','mpp-7916-iso/bin','v4l2-request-iso/lib','v4l2-request-iso/bin','v4l2-request-iso/libexec','v4l2-crop-v3-iso/lib']
for v in prefixes:
 p=Path('/home/orangepi')/v;assert p.exists(),str(p)
 for q in p.rglob('*'):
  if '__pycache__' in q.parts or q.suffix=='.pyc':continue
  if q.is_symlink() or q.is_file():paths.add(str(q))
rows=[];total=0
for name in sorted(paths):
 p=Path(name);q=D/name.lstrip('/');q.parent.mkdir(exist_ok=True,parents=True);st=p.lstat();row=dict(path=name,mode=stat.S_IMODE(st.st_mode),uid=st.st_uid,gid=st.st_gid)
 if p.is_symlink():row['symlink']=os.readlink(p);q.symlink_to(row['symlink'])
 else:
  assert p.is_file(),name;row['sha256']=hashlib.sha256(p.read_bytes()).hexdigest();row['bytes']=st.st_size;total+=st.st_size;shutil.copy2(p,q)
 rows.append(row)
manifest=dict(kernel_release=os.uname().release,uts_version=os.uname().version,root_uuid='dfc3fd05-53e0-4724-acd2-4dfebce826f3',boot_id=Path('/proc/sys/kernel/random/boot_id').read_text().strip(),restore_files=rows,bytes=total,boot_links={'Image':'vmlinuz-7.3.0-hw5b','dtb':'dtb-7.3.0-hw5b','uInitrd':'uInitrd-7.3.0-hw5b'},profile_manifest_sha256=hashlib.sha256((R/'manifest.json').read_bytes()).hexdigest(),scope='All installed7.3 modules+bootfiles, exact loader gates/services, firmware and isolated GPU/NPU/RGA/MPP/GStreamer installed binaries/libraries/Python; does not snapshot unrelated OS or test assets/results')
(D/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');os.sync();print(json.dumps(dict(result='SNAPSHOT_CREATED',files=len(rows),bytes=total,manifest_sha256=hashlib.sha256((D/'manifest.json').read_bytes()).hexdigest())),flush=True)
