#!/usr/bin/env python3
from pathlib import Path
import os,json,re,subprocess,hashlib
D=Path(os.environ.get('CRYPTO_TEST_OUTPUT_DIR','/home/orangepi/all-drivers-results/crypto73-kernel-kat'));D.mkdir(parents=True,exist_ok=True)
module=Path('/home/orangepi/all-drivers-tests/rkcrypto_hwkat.ko');assert hashlib.sha256(module.read_bytes()).hexdigest()=='f763623253ec18bba934b9444b4ef233a30c63c223e9283bd5cfefcbde7210b4'
assert not Path('/sys/module/rkcrypto_hwkat').exists()
policy=Path('/proc/sys/crypto/af_alg_restrict');original=policy.read_text();assert original.strip()=='1'
def stats():
 text=Path('/sys/kernel/debug/fe370000.crypto/stats').read_text();rows={}
 for l in text.splitlines():
  m=re.match(r'(\S+) \S+ reqs=(\d+) fallback=(\d+)',l)
  if m:rows[m[1]]={'reqs':int(m[2]),'fallback':int(m[3])}
 return text,rows
def irq():
 rows=[l for l in Path('/proc/interrupts').read_text().splitlines() if 'rk-crypto' in l];assert len(rows)==1;return sum(map(int,rows[0].split(':',1)[1].split()[:os.cpu_count()]))
btext,before=stats();ib=irq();(D/'stats-before.txt').write_text(btext)
try:
 subprocess.run(['insmod',str(module)],check=True,timeout=30)
 assert int(Path('/sys/module/rkcrypto_hwkat/parameters/completed_jobs').read_text())==23
 text,after=stats();ia=irq();(D/'stats-after.txt').write_text(text)
 minimum={'ecb-aes-rk2':6,'cbc-aes-rk2':6,'xts-aes-rk2':4,**{'rk2-'+n:1 for n in ['md5','sha1','sha224','sha256','sha384','sha512','sm3']}}
 delta={name:{k:after[name][k]-before[name][k] for k in ['reqs','fallback']} for name in minimum}
 assert all(delta[name]['reqs']>=count and delta[name]['fallback']==0 for name,count in minimum.items()),delta
 assert ia-ib>=23,(ib,ia)
 assert policy.read_text()==original
 result={'result':'PASS','test':'23 fixed known-answer kernel API jobs, driver names verified within module','hardware_stats_delta':delta,'hardware_irq_delta':ia-ib,'module_sha256':'f763623253ec18bba934b9444b4ef233a30c63c223e9283bd5cfefcbde7210b4','af_alg_restrict_before_after':int(original),'general_user_crypto_api_exposed':False}
 (D/'result.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result),flush=True);print('CRYPTO_V2_HARDWARE_RESULTS_PASS',flush=True)
finally:
 if Path('/sys/module/rkcrypto_hwkat').exists():subprocess.run(['rmmod','rkcrypto_hwkat'],check=True,timeout=15)
 assert policy.read_text()==original
