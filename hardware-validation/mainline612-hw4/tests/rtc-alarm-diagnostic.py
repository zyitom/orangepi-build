from pathlib import Path
import os,ctypes as C,fcntl,struct,time,json,select,subprocess
D=Path('/home/orangepi/all-drivers-results/rtc-alarm-diagnostic');D.mkdir(exist_ok=True,parents=True)
assert Path('/sys/bus/i2c/devices/6-0051/driver').resolve().name=='rtc-hym8563'
p=Path('/sys/class/rtc/rtc0/wakealarm');assert not p.read_text().strip()
class Msg(C.Structure):_fields_=[('addr',C.c_uint16),('flags',C.c_uint16),('len',C.c_uint16),('buf',C.c_void_p)]
class Xfer(C.Structure):_fields_=[('msgs',C.POINTER(Msg)),('nmsgs',C.c_uint32)]
lib=C.CDLL(None,use_errno=True);bus=os.open('/dev/i2c-6',os.O_RDWR|os.O_CLOEXEC);fd=os.open('/dev/rtc0',os.O_RDONLY|os.O_NONBLOCK)
def readregs():
 # Atomic register-pointer write + read; no register data written. Same transaction type as RTC driver.
 index=C.create_string_buffer(b'\0',1);data=C.create_string_buffer(13);msgs=(Msg*2)(Msg(0x51,0,1,C.addressof(index)),Msg(0x51,1,13,C.addressof(data)));x=Xfer(msgs,2)
 r=lib.ioctl(bus,0x0707,C.byref(x));assert r==2,(r,C.get_errno());return list(data.raw)
def irqs():
 s=Path('/proc/interrupts').read_text();return sum(sum(map(int,l.split(':',1)[1].split()[:8])) for l in s.splitlines() if 'hym8563' in l)
def gpio():
 try:return [l.strip() for l in Path('/sys/kernel/debug/gpio').read_text().splitlines() if 'hym8563' in l or 'rtc' in l]
 except OSError:return []
rows=[];before=irqs();now=int(time.time());target=((now+65)//60)*60;events=None
(D/'dmesg-before.txt').write_bytes(subprocess.check_output(['dmesg']));(D/'interrupts-before.txt').write_text(Path('/proc/interrupts').read_text());rows.append({'phase':'before','regs':readregs(),'gpio':gpio(),'irq':before})
try:
 p.write_text(str(target));actual=int(p.read_text());deadline=time.monotonic()+max(0,actual-time.time())+12
 while time.monotonic()<deadline:
  rows.append({'utc_epoch':time.time(),'regs':readregs(),'gpio':gpio(),'irq':irqs()});print(json.dumps(rows[-1]),flush=True)
  if select.select([fd],[],[],2)[0]:events=int.from_bytes(os.read(fd,8),'little');break
 after=irqs();r={'result':'PASS' if events and events&0x20 and after>before else 'NO_USER_RTC_EVENT' if after>before else 'NO_HARDWARE_IRQ','boot_id':Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'target_epoch':actual,'irq_before':before,'irq_after':after,'rtc_event':events,'register_rows':rows,'rtc_clock_not_set':True,'i2c_register_data_not_written':True,'system_suspend_attempted':False};(D/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
finally:p.write_text('0');os.close(fd);os.close(bus)
