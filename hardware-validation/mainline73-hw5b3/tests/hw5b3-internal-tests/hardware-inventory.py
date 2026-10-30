#!/usr/bin/env python3
"""Read-only inventory; binding/enumeration is deliberately not a functional PASS."""
import json,pathlib,subprocess
P=pathlib.Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-hw5b3-internal/inventory');P.mkdir(parents=True,exist_ok=True)
def read(p):
 try:return pathlib.Path(p).read_text().strip()
 except (OSError,UnicodeError):return None
root=pathlib.Path('/sys/firmware/devicetree/base');nodes={}
for c in root.rglob('compatible'):
 try:
  node=c.parent;nodes['/'+str(node.relative_to(root))]={'compatible':c.read_bytes().rstrip(b'\0').decode().split('\0'),'status':(node/'status').read_bytes().rstrip(b'\0').decode() if (node/'status').exists() else 'okay(default)'}
 except (OSError,UnicodeError):pass
platform={}
for d in pathlib.Path('/sys/bus/platform/devices').iterdir():
 if (d/'driver').is_symlink():platform[d.name]={'driver':(d/'driver').resolve().name,'of_node':str((d/'of_node').resolve().relative_to(root)) if (d/'of_node').is_symlink() and (d/'of_node').resolve().is_relative_to(root) else None}
usb=[]
for d in pathlib.Path('/sys/bus/usb/devices').glob('usb*'):usb.append({'name':d.name,'product':read(d/'product'),'version':read(d/'version'),'speed':read(d/'speed'),'idVendor':read(d/'idVendor'),'idProduct':read(d/'idProduct')})
pci=[d.name for d in pathlib.Path('/sys/bus/pci/devices').iterdir()]
drm={d.name:read(d/'status') for d in pathlib.Path('/sys/class/drm').glob('card*-*') if (d/'status').exists()}
report={'status':'INVENTORY_ONLY_NO_FUNCTIONAL_PASS','boot_id':read('/proc/sys/kernel/random/boot_id'),'uname':subprocess.check_output(['uname','-a'],text=True).strip(),'kernel_taint':read('/proc/sys/kernel/tainted'),'deferred_devices':read('/sys/kernel/debug/devices_deferred'),'platform_bound_drivers':platform,'dt_compatible_status':nodes,'usb_root_hubs':usb,'usb_endpoints':[d.name for d in pathlib.Path('/sys/bus/usb/devices').iterdir() if (d/'idVendor').exists() and not d.name.startswith('usb')],'pci_endpoints':pci,'drm_connectors':drm,'soundcards':read('/proc/asound/cards'),'cpufreq':{p.name:{n:read(p/n) for n in ['affected_cpus','scaling_driver','scaling_governor','scaling_min_freq','scaling_max_freq']} for p in pathlib.Path('/sys/devices/system/cpu/cpufreq').glob('policy*')},'watchdog':'platform driver bound; device intentionally never opened or armed by this test','serial':'existing sole host reader retained; no competing reader or loopback','limits':'No external display/camera/USB/PCIe/audio/CAN/EtherCAT endpoint; no EEPROM/OTP/SPI writes, no reboot or suspend.'}
(P/'result.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:report[k] for k in ['status','boot_id','kernel_taint','deferred_devices','usb_endpoints','pci_endpoints','drm_connectors','soundcards','cpufreq']}))
