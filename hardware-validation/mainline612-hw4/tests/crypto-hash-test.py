#!/usr/bin/env python3
import socket,mmap,hashlib,json,pathlib,re,time
from cryptography.hazmat.primitives.ciphers import Cipher,algorithms,modes
D=pathlib.Path('/home/orangepi/hw-verify-20261027/crypto-v2-probe');D.mkdir(exist_ok=True)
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
for name in ['md5','sha1','sha224','sha256','sha384','sha512','sm3']:
    driver='rk2-'+name;_,b=stats();s=socket.socket(socket.AF_ALG,socket.SOCK_SEQPACKET,0);s.bind(('hash',driver));op,_=s.accept();print('HASH_SUBMIT',driver,flush=True);op.sendall(plain);print('HASH_SENT',driver,flush=True);got=op.recv(128);expected=hashlib.new(name,plain).digest();assert got==expected,(driver,got.hex(),expected.hex());op.close();s.close();delta=diff_stats(driver,b);r={'algorithm':name,'bytes':len(plain),'result':'PASS','hardware_stats_delta':delta};report.append(r);print(json.dumps(r),flush=True)
text,_=stats();(D/'stats-after-tests.txt').write_text(text);(D/'hash-results.json').write_text(json.dumps(report,indent=2)+'\n');print('CRYPTO_V2_HARDWARE_HASH_RESULTS_PASS',flush=True)
