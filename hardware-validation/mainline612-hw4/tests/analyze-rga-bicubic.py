#!/usr/bin/env python3
"""Characterize hardware filters; fitted phase is evidence, not an oracle."""
import hashlib,json,pathlib,sys
import numpy as np

root=pathlib.Path(sys.argv[1])
def image(path,w,h):
    return np.frombuffer(path.read_bytes(),dtype=np.uint8).reshape(h,w,4)

def kernel(t,b,c):
    x=np.abs(t); y=np.zeros_like(x,dtype=float)
    a=x<1; d=(x>=1)&(x<2)
    y[a]=((12-9*b-6*c)*x[a]**3+(-18+12*b+6*c)*x[a]**2+6-2*b)/6
    y[d]=((-b-6*c)*x[d]**3+(6*b+30*c)*x[d]**2+(-12*b-48*c)*x[d]+8*b+24*c)/6
    return y

def resize(src,w,h,b,c,phase,rounding):
    sh,sw,_=src.shape
    def axis(s,d):
        if s==d:return np.arange(d,dtype=float)
        if phase=='half_pixel':return (np.arange(d)+.5)*s/d-.5
        if phase=='align_corners':return np.arange(d)*(s-1)/(d-1)
        q=((s-1)*65536)//(d-1)
        if ((s-1)*65536)%(d-1)==0:q-=1
        return np.arange(d)*q/65536+(-1 if phase=='driver_minus_one' else 0)
    def taps(coords,s):
        ix=np.floor(coords).astype(int)[:,None]+np.arange(-1,3)[None,:]
        weight=kernel(coords[:,None]-ix,b,c)
        return np.clip(ix,0,s-1),weight
    ix,wx=taps(axis(sw,w),sw);iy,wy=taps(axis(sh,h),sh)
    tmp=src.astype(float) if sw==w else (src.astype(float)[:,ix,:]*wx[None,:,:,None]).sum(axis=2)
    if rounding=='floor_each':tmp=np.clip(np.floor(tmp),0,255)
    out=tmp if sh==h else (tmp[iy,:,:]*wy[:,:,None,None]).sum(axis=1)
    return np.clip(np.floor(out) if rounding=='floor_each' else np.floor(out+.5),0,255).astype(np.uint8)

summary={'scope':'Filter/geometry characterization; standard kernels and fitted phases are hypotheses, not normative acceptance','modes':{}}
for mode in range(4):
    d=root/('mode'+str(mode));prefix=d/'sample'
    if not d.exists():continue
    rows=[json.loads(l) for l in (d/'run.log').read_text().splitlines() if l.startswith('{')]
    out={'integrity_cases':len(rows),'integrity_failures':sum(r['integrity_result']!='PASS' for r in rows),'ramps':[],'interpolation_pairs':[],'kernel_comparisons':[]}
    for w,h in [(256,128),(128,256),(256,256),(192,192),(384,384)]:
        for pattern in ['constant','x-ramp','y-ramp','impulse','step','checker','random']:
            linear=image(pathlib.Path(str(prefix)+f'-{pattern}-{w}x{h}-linear.bin'),w,h)
            cubic=image(pathlib.Path(str(prefix)+f'-{pattern}-{w}x{h}-cubic.bin'),w,h)
            out['interpolation_pairs'].append({'pattern':pattern,'size':[w,h],'equal':np.array_equal(linear,cubic),'max_abs':int(np.abs(linear.astype(int)-cubic.astype(int)).max())})
            if pattern in ['x-ramp','y-ramp']:
                v=cubic[h//2,:,0] if pattern=='x-ramp' else cubic[:,w//2,0]
                x=np.arange(len(v));keep=(x>=16)&(x<len(v)-16);a,b=np.polyfit(x[keep],v[keep].astype(float)-64,1)
                out['ramps'].append({'pattern':pattern,'size':[w,h],'fitted_slope':float(a),'fitted_intercept_including_quantization':float(b),'caveat':'Fit only; does not establish API coordinate contract'})
        # Use seeded random as a holdout for phase/kernel candidates, never as a new oracle.
        actual=image(pathlib.Path(str(prefix)+f'-random-{w}x{h}-cubic.bin'),w,h)
        src=image(pathlib.Path(str(prefix)+'-random-input.bin'),128,128)
        comparisons=[]
        for name,b,c in [('Catrom',0,.5),('Spline',1,0),('Mitchell',1/3,1/3),('Keys_A_minus_075_hypothesis',0,.75)]:
            for phase in ['half_pixel','align_corners','driver_zero','driver_minus_one']:
                for rounding in ['nearest_final','floor_each']:
                    predicted=resize(src,w,h,b,c,phase,rounding)
                    delta=actual[8:-8,8:-8,:3].astype(float)-predicted[8:-8,8:-8,:3]
                    comparisons.append({'kernel':name,'phase':phase,'rounding':rounding,'mae':float(np.abs(delta).mean()),'max_abs':float(np.abs(delta).max()),'rmse':float(np.sqrt(np.square(delta).mean()))})
        out['kernel_comparisons'].append({'size':[w,h],'best_hypotheses':sorted(comparisons,key=lambda v:v['rmse'])[:5],'not_acceptance':True})
    out['binary_files_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(d.glob('*.bin'))}
    summary['modes'][str(mode)]=out
(root/'analysis.json').write_text(json.dumps(summary,indent=2)+'\n')
print(json.dumps({k:{'integrity_cases':v['integrity_cases'],'integrity_failures':v['integrity_failures'],'requested_filter_outputs_identical':all(p['equal'] for p in v['interpolation_pairs']),'best_2x_random':v['kernel_comparisons'][2]} for k,v in summary['modes'].items()},indent=2))
