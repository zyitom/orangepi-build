import subprocess,pathlib,json,time
D=pathlib.Path(__file__).resolve().parent/'network73';D.mkdir(exist_ok=False)
def ssh(cmd):return subprocess.check_output(['ssh','-o','ConnectTimeout=6','orangepi@10.0.0.2',cmd],text=True,timeout=35)
def counters():return {n:int(ssh('cat /sys/class/net/eth0/statistics/'+n)) for n in ['rx_errors','tx_errors','rx_dropped','tx_dropped']}
before=counters();rows=[]
with (D/'payload-host.json').open('w') as f:
 host=subprocess.Popen(['python3','hardware-validation/mainline612-hw4/tests/network-payload.py','host'],stdout=f,stderr=subprocess.PIPE,text=True)
 try:
  time.sleep(.4);v=ssh('python3 /home/orangepi/all-drivers-tests/network-payload73.py board');(D/'payload-board.json').write_text(v);assert json.loads(v)['result']=='PASS';host.wait(timeout=40);assert host.returncode==0,host.stderr.read()
 finally:
  if host.poll() is None:host.terminate();host.wait(timeout=5)
for reverse in [False,True]:
 label='host-to-board' if reverse else 'board-to-host'
 with (D/(label+'-host.json')).open('w') as f:
  server=subprocess.Popen(['iperf3','-s','-1','-B','10.0.0.1','-p','5298','-J'],stdout=f,stderr=subprocess.PIPE,text=True)
  try:
   time.sleep(.3);v=ssh('iperf3 -c 10.0.0.1 -p 5298 -t 5 -J'+(' -R' if reverse else ''));(D/(label+'-board.json')).write_text(v);j=json.loads(v);assert 'error' not in j,j;server.wait(timeout=15);assert server.returncode==0,server.stderr.read()
  finally:
   if server.poll() is None:server.terminate();server.wait(timeout=5)
 b=j['end'];row=dict(direction=label,bits_per_second=b['sum_received']['bits_per_second'],bytes=b['sum_received']['bytes'],retransmits=b['sum_sent'].get('retransmits'));rows.append(row);print(json.dumps(row),flush=True)
 assert row['bytes']>0 and row['bits_per_second']>800000000 and row['retransmits']==0,row
after=counters();assert before==after,(before,after)
r=dict(result='PASS',boot_id=ssh('cat /proc/sys/kernel/random/boot_id').strip(),payload=json.loads((D/'payload-board.json').read_text()),iperf=rows,error_drop_counters_before=before,error_drop_counters_after=after);(D/'result.json').write_text(json.dumps(r,indent=2));print(json.dumps(r),flush=True)
