#!/usr/bin/env python3
import socket,mmap,pathlib,re,json,hashlib
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
D=pathlib.Path('/home/orangepi/hw-verify-20261027/crypto-v2-probe');P=pathlib.Path('/sys/kernel/debug/fe370000.crypto/stats');result=[]
def stat(driver):
    m=re.search(r'^'+re.escape(driver)+r' \S+ reqs=(\d+) fallback=(\d+)',P.read_text(),re.M);assert m;return tuple(map(int,m.groups()))
for mode in ['ecb','cbc','xts']:
    key=bytes(range(32 if mode=='xts' else 16));iv=bytes(range(16));driver=mode+'-aes-rk2'
    for n,misaligned in [(16,False),(8192,False),(32768,False),(1024,True)]:
        x=bytes((i*29+7)%256 for i in range(n));m={'ecb':modes.ECB(),'cbc':modes.CBC(iv),'xts':modes.XTS(iv)}[mode];enc=Cipher(algorithms.AES(key),m).encryptor();ref=enc.update(x)+enc.finalize();before=stat(driver)
        s=socket.socket(socket.AF_ALG,socket.SOCK_SEQPACKET,0);s.bind(('skcipher',driver));s.setsockopt(socket.SOL_ALG,socket.ALG_SET_KEY,key)
        for opnum,data,want in [(socket.ALG_OP_ENCRYPT,x,ref),(socket.ALG_OP_DECRYPT,ref,x)]:
            op,_=s.accept();kw={'op':opnum}
            if mode!='ecb':kw['iv']=iv
            op.sendmsg_afalg([data],**kw)
            with mmap.mmap(-1,n+1) as buf:
                view=memoryview(buf)[int(misaligned):int(misaligned)+n]
                size=op.recv_into(view,n);actual=bytes(view[:size]);view.release()
            assert actual==want,(driver,n,misaligned,len(actual));op.close()
        s.close();after=stat(driver);delta=[b-a for a,b in zip(before,after)]
        software_expected = misaligned or (mode=='xts' and n>4096)
        # Upstream driver explicitly restricts XTS to one source/destination SG.
        assert delta==([0,2] if software_expected else [2,0]),(driver,n,misaligned,delta)
        row={'algorithm':driver,'bytes':n,'misaligned_destination':misaligned,'reqs_delta':delta[0],'fallback_delta':delta[1],'result':'PASS'};result.append(row);(D/'boundary-results.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(row),flush=True)
for name in ['sha256','sm3']:
    driver='rk2-'+name
    for n in [0,15,32768]:
        data=bytes((i*7+11)%256 for i in range(n));before=stat(driver);s=socket.socket(socket.AF_ALG,socket.SOCK_SEQPACKET,0);s.bind(('hash',driver));op,_=s.accept()
        if data:op.sendall(data)
        actual=op.recv(128);assert actual==hashlib.new(name,data).digest(),(driver,n);op.close();s.close();after=stat(driver);delta=[b-a for a,b in zip(before,after)]
        assert delta[0]==0,(driver,n,delta)
        if n:assert delta[1]>0,(driver,n,delta)
        row={'algorithm':driver,'bytes':n,'reqs_delta':delta[0],'fallback_delta':delta[1],'result':'PASS','note':'Empty or hardware-constrained request handled by software'};result.append(row);(D/'boundary-results.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(row),flush=True)
(D/'boundary-results.json').write_text(json.dumps(result,indent=2)+'\n');print('CRYPTO_BOUNDARIES_PASS',flush=True)
