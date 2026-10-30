#!/usr/bin/env python3
import socket,mmap,hashlib,json,pathlib,re,time,os
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
D=pathlib.Path(os.environ.get('CRYPTO_TEST_OUTPUT_DIR','/home/orangepi/hw-verify-20261027/crypto-v2-probe'));D.mkdir(parents=True,exist_ok=True)
ST=pathlib.Path('/sys/kernel/debug/fe370000.crypto/stats')
def stats():
    text=ST.read_text();rows={}
    for line in text.splitlines():
        m=re.match(r'(\S+) \S+ reqs=(\d+) fallback=(\d+)',line)
        if m:rows[m[1]]={'reqs':int(m[2]),'fallback':int(m[3])}
    return text,rows
def diff_stats(name,before):
    txt,now=stats();result={k:now[name][k]-before[name][k] for k in ('reqs','fallback')}
    assert result['reqs']>0 and result['fallback']==0,(name,result,txt)
    return result
plain=bytes.fromhex('00112233445566778899aabbccddeeff')*64;iv=bytes(range(16));report=[]
for mode,keylens in [('ecb',[16,24,32]),('cbc',[16,24,32]),('xts',[32,64])]:
    for keylen in keylens:
        key=bytes(range(keylen));mode_obj={'ecb':modes.ECB(),'cbc':modes.CBC(iv),'xts':modes.XTS(iv)}[mode]
        enc=Cipher(algorithms.AES(key),mode_obj).encryptor();ref=enc.update(plain)+enc.finalize();driver=mode+'-aes-rk2';_,b=stats()
        s=socket.socket(socket.AF_ALG,socket.SOCK_SEQPACKET,0);s.bind(('skcipher',driver));s.setsockopt(socket.SOL_ALG,socket.ALG_SET_KEY,key)
        for operation,data,expected in [(socket.ALG_OP_ENCRYPT,plain,ref),(socket.ALG_OP_DECRYPT,ref,plain)]:
            op,_=s.accept();op.settimeout(5);kwargs={'op':operation}
            if mode!='ecb':kwargs['iv']=iv
            op.sendmsg_afalg([data],**kwargs)
            with mmap.mmap(-1,len(data)) as out:
                got=op.recv_into(out,len(data));actual=out[:got]
            assert actual==expected,(driver,keylen,operation,len(actual),actual[:16].hex(),expected[:16].hex());op.close()
        s.close();delta=diff_stats(driver,b);r={'algorithm':mode.upper()+'-AES','key_bytes':keylen,'bytes':len(plain),'directions':['encrypt','decrypt'],'result':'PASS','hardware_stats_delta':delta};report.append(r);(D/'results.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(r),flush=True)
for name in ['md5','sha1','sha224','sha256','sha384','sha512','sm3']:
    driver='rk2-'+name;_,b=stats();s=socket.socket(socket.AF_ALG,socket.SOCK_SEQPACKET,0);s.bind(('hash',driver));op,_=s.accept();op.sendall(plain);got=op.recv(128);expected=hashlib.new(name,plain).digest();assert got==expected,(driver,got.hex(),expected.hex());op.close();s.close();delta=diff_stats(driver,b);r={'algorithm':name,'bytes':len(plain),'result':'PASS','hardware_stats_delta':delta};report.append(r);(D/'results.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(r),flush=True)
text,_=stats();(D/'stats-after-tests.txt').write_text(text);(D/'results.json').write_text(json.dumps(report,indent=2)+'\n');print('CRYPTO_V2_HARDWARE_RESULTS_PASS',flush=True)
