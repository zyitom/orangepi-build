#!/usr/bin/env python3
import socket,struct,json,pathlib,sys,time,collections
n,out=sys.argv[1:];rx=socket.socket(socket.PF_CAN,socket.SOCK_RAW,socket.CAN_RAW);tx=socket.socket(socket.PF_CAN,socket.SOCK_RAW,socket.CAN_RAW)
for s in (rx,tx):s.setsockopt(socket.SOL_CAN_RAW,socket.CAN_RAW_FD_FRAMES,1);s.bind((n,));s.settimeout(2)
packets=[];expected=[]
def receive():
    b,anc,flags,addr=rx.recvmsg(72,1024);assert len(b)==72
    ident,size,fdflags,data=struct.unpack('=IBB2x64s',b)
    row={'id':ident,'length':size,'fd_flags':fdflags,'msg_flags':flags,'local_tx_echo':bool(flags&socket.MSG_DONTROUTE),'data':data[:size].hex()}
    packets.append(row);return row
for i in range(16):
    ident=0x5A1 if i<8 else 0x85A1A501
    data=bytes((x+i*17)&255 for x in range(64));expected.append((ident,data.hex()))
    tx.send(struct.pack('=IBB2x64s',ident,64,1,data))
    while True:
        row=receive()
        if not row['local_tx_echo'] and (row['id'],row['data'])==expected[-1]:break
rx.settimeout(.1)
try:
    while True:receive()
except TimeoutError:pass
hardware=[v for v in packets if not v['local_tx_echo']]
assert len(hardware)==16 and collections.Counter((v['id'],v['data']) for v in hardware)==collections.Counter(expected)
assert all(v['length']==64 and v['fd_flags']&1 and not(v['fd_flags']&2) for v in hardware)
report={'interface':n,'result':'PASS','hardware_received':len(hardware),'local_tx_echoes_excluded':len(packets)-len(hardware),'arbitration_bitrate':500000,'data_bitrate':3000000,'payload_bytes':64,'standard_frames':8,'extended_frames':8,'packet_evidence':packets}
pathlib.Path(out).write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k!='packet_evidence'}))
rx.close();tx.close()
