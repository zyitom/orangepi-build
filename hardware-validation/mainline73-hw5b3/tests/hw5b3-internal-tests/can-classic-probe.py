import socket,struct,json,pathlib,sys,collections
n,out=sys.argv[1:];rx=socket.socket(socket.PF_CAN,socket.SOCK_RAW,socket.CAN_RAW);tx=socket.socket(socket.PF_CAN,socket.SOCK_RAW,socket.CAN_RAW)
for s in [rx,tx]:s.bind((n,));s.settimeout(2)
packets=[];expected=[]
for i in range(16):
 ident=0x5A1 if i<8 else 0x85A1A501;data=bytes((x*7+i*19)&255 for x in range(8));expected.append((ident,data.hex()));tx.send(struct.pack('=IB3x8s',ident,8,data))
 while True:
  b,anc,flags,addr=rx.recvmsg(16,1024);assert len(b)==16;ident2,size,data2=struct.unpack('=IB3x8s',b);r={'id':ident2,'size':size,'data':data2[:size].hex(),'local_tx_echo':bool(flags&socket.MSG_DONTROUTE)};packets.append(r)
  if not r['local_tx_echo'] and (ident2,r['data'])==expected[-1]:break
rx.settimeout(.1)
try:
 while True:
  b,anc,flags,addr=rx.recvmsg(16,1024);ident,size,data=struct.unpack('=IB3x8s',b);packets.append({'id':ident,'size':size,'data':data[:size].hex(),'local_tx_echo':bool(flags&socket.MSG_DONTROUTE)})
except TimeoutError:pass
hardware=[r for r in packets if not r['local_tx_echo']];assert len(hardware)==16 and collections.Counter((r['id'],r['data']) for r in hardware)==collections.Counter(expected)
r={'result':'PASS','interface':n,'hardware_received':16,'local_tx_echo_excluded':len(packets)-16,'standard_frames':8,'extended_frames':8,'payload_bytes':8,'packets':packets};pathlib.Path(out).write_text(json.dumps(r,indent=2)+'\n');print(json.dumps({k:v for k,v in r.items() if k!='packets'}));rx.close();tx.close()
