import os,time,json,pathlib
p=pathlib.Path('/home/orangepi/all-drivers-results/resume-current-model-20261029-121920-additional73/phc');p.mkdir()
fd=os.open('/dev/ptp0',os.O_RDONLY|os.O_CLOEXEC);clockid=((~fd)<<3)|3
try:
 rows=[]
 for i in range(4):
  rows.append({'monotonic':time.monotonic(),'phc':time.clock_gettime(clockid)});time.sleep(.25)
 delta=rows[-1]['phc']-rows[0]['phc'];ref=rows[-1]['monotonic']-rows[0]['monotonic'];assert abs(delta-ref)<.05 and delta>0
 r={'result':'PASS','boot_id':pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip(),'samples':rows,'clock_name':pathlib.Path('/sys/class/ptp/ptp0/clock_name').read_text().strip(),'phc_elapsed':delta,'monotonic_elapsed':ref,'clock_adjusted':False,'scope':'hardware PHC readable and advancing; no external time reference or timestamp accuracy qualification'};(p/'result.json').write_text(json.dumps(r,indent=2));print(json.dumps(r))
finally:os.close(fd)
