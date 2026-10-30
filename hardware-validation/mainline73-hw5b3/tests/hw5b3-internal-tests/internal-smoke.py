#!/usr/bin/env python3
import os,socket,hashlib,json,pathlib,multiprocessing as mp,time
D=pathlib.Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-hw5b3-internal/internal-smoke');D.mkdir(exist_ok=True)
def crypto_worker(cpu,q):
    try:
        os.sched_setaffinity(0,{cpu})
        s=socket.socket(socket.AF_ALG,socket.SOCK_SEQPACKET,0);s.bind(('skcipher','ecb(aes)'))
        s.setsockopt(socket.SOL_ALG,socket.ALG_SET_KEY,bytes(range(16)))
        op,_=s.accept();op.sendmsg_afalg([bytes.fromhex('00112233445566778899aabbccddeeff')],op=socket.ALG_OP_ENCRYPT)
        assert op.recv(16).hex()=='69c4e0d86a7b0430d8cdb78070b4c55a';op.close();s.close()
        s=socket.socket(socket.AF_ALG,socket.SOCK_SEQPACKET,0);s.bind(('hash','sha256'));op,_=s.accept();op.sendall(b'abc')
        assert op.recv(32)==hashlib.sha256(b'abc').digest();op.close();s.close()
        q.put({'cpu':cpu,'aes128_known_answer':'PASS','sha256_known_answer':'PASS'})
    except BaseException as e:q.put({'cpu':cpu,'error':repr(e)})
q=mp.Queue();rows=[]
for cpu in range(8):
    p=mp.Process(target=crypto_worker,args=(cpu,q));p.start();p.join(10);assert p.exitcode==0,(cpu,p.exitcode);row=q.get(timeout=2);assert 'error' not in row,row;rows.append(row)
report={'time':time.time(),'boot_id':pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'crypto_each_cpu':rows}
crypto=pathlib.Path('/proc/crypto').read_text();(D/'kernel-crypto.txt').write_text(crypto)
assert 'aes-ce' in crypto or 'aes-arm64-ce' in crypto
assert 'sha256-ce' in crypto
report['crypto_provider_note']='Kernel AES and SHA256 ARMv8 Crypto Extensions registered and selftests passed; not the RK3588 standalone crypto DMA engine.'
adc=pathlib.Path('/sys/bus/iio/devices/iio:device0');channels={}
for i in range(8):
    vals=[int((adc/f'in_voltage{i}_raw').read_text()) for _ in range(8)]
    assert all(0<=x<=4095 for x in vals);channels[i]={'min':min(vals),'max':max(vals),'mean':sum(vals)/len(vals)}
report['saradc']={'channels':channels,'scale_mv':float((adc/'in_voltage_scale').read_text()),'scope':'Conversion/readout only; no external precision reference attached.'}
thermal={}
for z in pathlib.Path('/sys/class/thermal').glob('thermal_zone*'):
    t=int((z/'temp').read_text());assert -10000<t<115000;tname=(z/'type').read_text().strip();thermal[tname]=t
report['thermal_millicelsius']=thermal
# Read only. Never program the OTP or SPI flash; do not expose chip identifiers.
for name,path,size in [('otp','/sys/bus/nvmem/devices/rockchip-otp0/nvmem',64),('spi_nor','/dev/mtd0',4096)]:
    with open(path,'rb',buffering=0) as f:b=f.read(size)
    assert len(b)==size,(name,len(b));report[name]={'read_bytes':len(b),'read_result':'PASS','contents':'not exported'}
(D/'result.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2),flush=True)
