from pathlib import Path
import os,time,subprocess,json,select,re,traceback,datetime
P=Path;D=P('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-deep73-rtc-repeat2');D.mkdir(exist_ok=False)
assert os.uname().release=='7.3.0-hw5b' and P('/proc/sys/kernel/tainted').read_text().strip()=='4096'
assert '[none]' in P('/sys/power/pm_test').read_text() and '[deep]' in P('/sys/power/mem_sleep').read_text()
subprocess.run(['/usr/local/lib/rk3588-hw5b3/matches.py'],check=True);subprocess.run(['/usr/local/lib/rk3588-hw5b3/restore-current73.py','--check-only'],check=True)
a=P('/sys/class/rtc/rtc0/wakealarm');assert not a.read_text().strip();w=P('/sys/bus/i2c/devices/6-0051/power/wakeup');assert w.read_text().strip()=='enabled'
settings={P('/sys/module/printk/parameters/console_suspend'):'N',P('/sys/power/pm_print_times'):'1',P('/sys/power/pm_debug_messages'):'1'};old={str(p):p.read_text() for p in settings};before=subprocess.check_output(['dmesg'],text=True);(D/'dmesg-before.txt').write_text(before);(D/'wakeup-sources-before.txt').write_text(P('/sys/kernel/debug/wakeup_sources').read_text());boot=P('/proc/sys/kernel/random/boot_id').read_text().strip()
def irq():return sum(sum(map(int,l.split()[1:9])) for l in P('/proc/interrupts').read_text().splitlines() if 'hym8563' in l)
r=dict(boot_id=boot,kernel_version=os.uname().version,clock_set_during_test=False,forced_reset_used=False,console_kept_active=True);fd=os.open('/dev/rtc0',os.O_RDONLY|os.O_NONBLOCK|os.O_CLOEXEC)
try:
 for p,v in settings.items():p.write_text(v)
 # If firmware never returns, a later user power-on boots the verified6.12#14 stack.
 subprocess.run(['/usr/local/lib/rk3588-rtc14/restore-current14.py'],check=True)
 now=int(P('/sys/class/rtc/rtc0/since_epoch').read_text());target=(now//60+1)*60
 if target-now<15:target+=60
 a.write_text(str(target));assert int(a.read_text())==target
 r.update(target_epoch=target,target_utc=datetime.datetime.fromtimestamp(target,datetime.timezone.utc).isoformat(),irq_before=irq(),rtc_before=now)
 (D/'armed.json').write_text(json.dumps(r,indent=2));os.sync();print('ACTUAL_DEEP_SLEEP_ARMED',json.dumps(r),flush=True)
 mono=time.monotonic();bt=time.clock_gettime(time.CLOCK_BOOTTIME);wall=time.time();P('/sys/power/state').write_text('mem')
 r.update(returned=True,monotonic_elapsed=time.monotonic()-mono,boottime_elapsed=time.clock_gettime(time.CLOCK_BOOTTIME)-bt,wall_elapsed=time.time()-wall,rtc_after=int(P('/sys/class/rtc/rtc0/since_epoch').read_text()),irq_after=irq())
 event=None
 if select.select([fd],[],[],3)[0]:event=int.from_bytes(os.read(fd,8),'little')
 r['rtc_event']=event;r['suspended_seconds']=r['boottime_elapsed']-r['monotonic_elapsed'];after=subprocess.check_output(['dmesg'],text=True);delta=after[len(before):] if after.startswith(before) else after
 assert r['suspended_seconds']>=5,r
 assert event and event&0xa0==0xa0 and r['irq_after']>r['irq_before'],r
 assert target<=r['rtc_after']<=target+4,r
 assert P('/proc/sys/kernel/random/boot_id').read_text().strip()==boot and P('/proc/sys/kernel/tainted').read_text().strip()=='4096'
 assert not re.search(r'Oops:|\bBUG:|WARNING:|synchronous external abort|IOMMU fault|PM:.*failed|returned -[1-9]',delta,re.I),delta[-5000:]
 r['result']='PASS';r['scope']='actual PSCI deep suspend and RTC-minute wake; console retained, no power consumption qualification'
except BaseException as e:
 r['result']='FAIL';r['exception']=repr(e);r['traceback']=traceback.format_exc()
finally:
 a.write_text('0');os.close(fd)
 for p,v in old.items():P(p).write_text(v)
 (D/'dmesg-after.txt').write_bytes(subprocess.check_output(['dmesg']));(D/'wakeup-sources-after.txt').write_text(P('/sys/kernel/debug/wakeup_sources').read_text());(D/'result.json').write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True)
 subprocess.run(['/usr/local/lib/rk3588-hw5b3/restore-current73.py'],check=True)
raise SystemExit(0 if r['result']=='PASS' else 1)
