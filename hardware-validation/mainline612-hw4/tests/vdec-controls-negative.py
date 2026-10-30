#!/usr/bin/env python3
"""Real, positively identified HEVC control bounds; no STREAMON or queued buffers."""
import ctypes as C,errno,os,pathlib,struct,json,subprocess,re
D=pathlib.Path(os.environ.get('VDEC_CONTROLS_OUTPUT','/home/orangepi/all-drivers-results/vdec-controls'));D.mkdir(parents=True,exist_ok=True)
class Ctrl(C.Structure):
 _pack_=1
 _fields_=[('id',C.c_uint32),('size',C.c_uint32),('reserved',C.c_uint32),('ptr',C.c_void_p)]
class Ctrls(C.Structure):
 _fields_=[('which',C.c_uint32),('count',C.c_uint32),('error_idx',C.c_uint32),('request_fd',C.c_int32),('reserved',C.c_uint32),('controls',C.POINTER(Ctrl))]
class Query(C.Structure):
 _fields_=[('id',C.c_uint32),('type',C.c_uint32),('name',C.c_char*32),('minimum',C.c_int64),('maximum',C.c_int64),('step',C.c_uint64),('default_value',C.c_int64),('flags',C.c_uint32),('elem_size',C.c_uint32),('elems',C.c_uint32),('nr_of_dims',C.c_uint32),('dims',C.c_uint32*4),('reserved',C.c_uint32*32)]
assert C.sizeof(Query)==232 and C.sizeof(Ctrl)==20 and C.sizeof(Ctrls)==32
lib=C.CDLL(None,use_errno=True)
def ioctl(fd,req,obj):
 C.set_errno(0);r=lib.ioctl(fd,req,C.byref(obj));return r,C.get_errno()
def irqs():return sum(sum(map(int,l.split()[1:9])) for l in pathlib.Path('/proc/interrupts').read_text().splitlines() if 'fdc38100.video-codec' in l)
node='/dev/video4';device=pathlib.Path('/sys/class/video4linux/video4/device/driver/module').resolve().name;assert device=='rockchip_vdec7',device
before=irqs();fd=os.open(node,os.O_RDWR|os.O_CLOEXEC);rows=[]
try:
 cap=C.create_string_buffer(104);assert ioctl(fd,0x80685600,cap)[0]==0
 driver=bytes(cap)[:16].split(bytes([0]))[0].decode();assert 'rkvdec' in driver,driver
 fmt=C.create_string_buffer(208);struct.pack_into('I',fmt,0,10);struct.pack_into('III',fmt,8,128,96,int.from_bytes(b'S265','little'));fmt[188]=bytes([1])
 r,e=ioctl(fd,0xc0d05605,fmt);assert r==0,(r,e)
 for kind,cid,size,maxelem,off in [('ST',0x00a40900+408,80,64,78),('LT',0x00a40900+409,4,32,2)]:
  q=Query(id=cid);r,e=ioctl(fd,0xc0e85667,q);assert r==0,(kind,'query',e);assert q.elem_size==size and q.nr_of_dims==1 and q.dims[0]==maxelem,(kind,q.elem_size,list(q.dims))
  rows.append({'kind':kind,'query_name':bytes(q.name).decode(),'max_elements':maxelem,'element_size':size,'result':'PASS'})
  def attempt(name,n,invalid=None,reject=False):
   p=C.create_string_buffer(n*size)
   if invalid is not None:struct.pack_into('H',p,invalid*size+off,0x8000)
   c=Ctrl(id=cid,size=n*size,ptr=C.addressof(p));cs=Ctrls(count=1,controls=C.pointer(c));r,e=ioctl(fd,0xc0205649,cs)
   if reject:assert r==-1 and e in [errno.EINVAL,errno.ERANGE,errno.ENOSPC,errno.E2BIG],(kind,name,r,e)
   else:assert r==0,(kind,name,r,e)
   rows.append({'kind':kind,'test':name,'elements':n,'returncode':r,'errno':e,'expected_rejection':reject,'result':'PASS'})
  attempt('valid_zero_max_payload',maxelem)
  attempt('oversized_payload',maxelem+1,reject=True)
  attempt('invalid_first_flags',maxelem,0,True)
  attempt('invalid_last_flags',maxelem,maxelem-1,True)
  attempt('valid_after_negative',maxelem)
finally:os.close(fd)
delta=irqs()-before;assert delta==0,delta
result={'result':'PASS','device':node,'module':device,'driver':driver,'boot_id':pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'checks':rows,'decoder_irq_delta':delta,'no_STREAMON_or_hardware_buffers':True,'positive_query_and_payload_proofs':True}
(D/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
