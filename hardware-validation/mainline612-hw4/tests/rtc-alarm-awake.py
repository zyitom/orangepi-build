from pathlib import Path
import os,json,time,select,struct,subprocess,calendar,datetime
D=Path('/home/orangepi/all-drivers-results/rtc-alarm-awake');D.mkdir(exist_ok=True,parents=True)
p=Path('/sys/class/rtc/rtc0/wakealarm');assert p.read_text().strip()=='','Existing scheduled alarm: do not disturb'
before=Path('/proc/interrupts').read_text();(D/'irq-before.txt').write_text(before)
fd=os.open('/dev/rtc0',os.O_RDONLY|os.O_NONBLOCK)
now=int(time.time());target=((now+65)//60)*60;start=time.monotonic();events=None
try:
 p.write_text(str(target));actual=int(p.read_text());assert target<=actual<=target+59,(target,actual)
 print(json.dumps({'phase':'alarm_armed_while_awake','target':actual,'wait_seconds':actual-now}),flush=True)
 while time.monotonic()-start<90:
  if select.select([fd],[],[],2)[0]:
   data=os.read(fd,8);events=int.from_bytes(data,'little');break
 assert events is not None and events&0x20 and events&0x80,events
 after=Path('/proc/interrupts').read_text();(D/'irq-after.txt').write_text(after)
 def irq(s):
  return sum(sum(int(x) for x in l.split(':',1)[1].split()[:8]) for l in s.splitlines() if 'hym8563' in l)
 assert irq(after)>irq(before)
 r={'result':'PASS','alarm_epoch':actual,'irq_event_flags':events,'rtc_hardware_irq_delta':irq(after)-irq(before),'elapsed_seconds':time.monotonic()-start,'system_suspend_attempted':False,'rtc_clock_not_set':True,'battery_retention_not_tested':True}
 (D/'result.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r),flush=True)
finally:
 p.write_text('0');os.close(fd)
 assert p.read_text().strip()==''
