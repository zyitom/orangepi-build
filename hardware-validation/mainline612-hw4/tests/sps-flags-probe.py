#!/usr/bin/env python3
import os,fcntl,struct,json
fd=os.open('/dev/video4',os.O_RDWR|os.O_CLOEXEC);rows=[]
try:
 for name,cid in [('H264_SPS',0x00a40900+2),('HEVC_SPS',0x00a40900+400)]:
  b=bytearray(68);struct.pack_into('I',b,0,cid);fcntl.ioctl(fd,0xc0445624,b,True);flags=struct.unpack_from('I',b,56)[0];assert flags&0x200,(name,hex(flags));rows.append({'control':name,'flags':hex(flags),'execute_on_write':True})
finally:os.close(fd)
print(json.dumps({'result':'PASS','controls':rows}))
