#!/usr/bin/env python3
"""Read-only follow-up for the unclassified RTC alarm failure; not yet run."""
import os,fcntl,struct,datetime,json,time
fd=os.open('/dev/rtc0',os.O_RDONLY|os.O_CLOEXEC)
try:
 b=bytearray(36);fcntl.ioctl(fd,0x80247009,b,True)
 sec,minute,hour,day,month,year,weekday,yday,isdst=struct.unpack('9i',b)
 d=datetime.datetime(year+1900,month+1,day,hour,minute,sec,tzinfo=datetime.timezone.utc)
 expected=(d.weekday()+1)%7
 r={'rtc_iso_utc':d.isoformat(),'hardware_weekday':weekday,'calendar_expected_weekday':expected,'weekday_matches':weekday==expected,'rtc_minus_system_seconds':d.timestamp()-time.time(),'result':'PASS' if weekday==expected else 'WEEKDAY_MISMATCH','clock_written':False,'alarm_tested':False}
 print(json.dumps(r));raise SystemExit(0 if weekday==expected else 1)
finally:os.close(fd)
