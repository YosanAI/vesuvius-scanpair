"""Recheck ScanPair and HARMOS on shared reconstruction pairs. See README.md."""
import csv
import gzip
import hashlib
import json
import sys
from pathlib import Path
import numpy as np

S, H = [Path(x).resolve() for x in sys.argv[1:3]]
sys.path[:0] = [str(S / 'src'), str(H)]
from scanpair.reconstruction import get_map, predict, inventory
from align import Transform
sys.path.insert(0, str(S / 'research'))
from fit import fit
from scanpair.reconstruction_model import evaluate

def full_wave(key):
    # Same linear solve as research/lock.py. No parameter search or test data here.
    folder=S/'research/data'
    lock=json.loads((folder/'lock.json').read_bytes())[key]
    controls=gzip.decompress((folder/f'calibration/{key}.json.gz').read_bytes())
    choice=(folder/f'selection/{key}.json').read_bytes()
    assert hashlib.sha256(controls).hexdigest()==lock['calibration']
    assert hashlib.sha256(choice).hexdigest()==lock['selection']
    raw,info=json.loads(controls),json.loads(choice)
    positions={s['id']:s['xyz'] for s in raw['plan']['sites']}
    kept=[r for r in raw['rows'] if r['status']=='ok']
    x=np.array([positions[r['id']] for r in kept])
    y=np.array([r['reference'] for r in kept])
    assert len(x)==info['accepted']
    return fit(x,y,info['ordinary'],info['wave'])


def read(path):
    with path.open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))

def write(name, rows):
    with open(name,'w',newline='',encoding='utf-8') as f:
        out=csv.DictWriter(f,fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)

def xyz(rows,pattern):
    return np.array([[float(r[pattern.format(a)] or 'nan') for a in 'xyz'] for r in rows])

def err(q,ref):
    return np.linalg.norm(q-ref,axis=1)

Sdata=read(S/'research/results/attempts.csv')
Hdata=read(H/'test/points.csv')
pairs=inventory()['pairs']
rows=[]
for key,info in pairs.items():
    s=info['scroll']
    a,c=info['source'],info['target']
    transform=H/'transforms'/s/(c+'-to-'+a)/'transform.json'
    if not transform.is_file():
        print('No exact match',s,a,c)
        continue
    harmos=Transform(transform)
    assert harmos.old.startswith(a) and harmos.new==c and harmos.fine['version']==2
    m=get_map(a,c)
    full=full_wave(key)
    for bench,data,source,targets in [
        ('ScanPair',Sdata,'{}',['ref_{}']),
        ('HARMOS',Hdata,'{}_old',['{}_new_block','{}_new_phase','{}_new_piece'])]:
        sub=[(i,r) for i,r in enumerate(data,2) if r['scroll']==s and
             (bench=='ScanPair' or r['status']=='kept')]
        indices,records=zip(*sub)
        p=xyz(records,source)
        pp=predict(p,m)
        pol=predict(p,m,'guarded')
        ordinary=predict(p,m,'ordinary')
        h=harmos(p)
        w=evaluate(p,full)
        assert np.isfinite(w).all() and np.all(w>=0) and np.all(w<=np.array(m["target_shape"])-1)
        assert np.isfinite(h).all() and np.all(h>=0) and np.all(h<=np.array(m['target_shape'])-1)
        assert pp.in_frame.all() and pol.in_frame.all() and ordinary.in_frame.all()
        for target in targets:
            ref=xyz(records,target)
            valid=np.isfinite(ref).all(axis=1)
            if not valid.any(): continue
            kind='CT' if bench=='ScanPair' else target.split('_')[-1]
            auto,locked,base,e,ew=[err(q,ref) for q in (pp.xyz,pol.xyz,ordinary.xyz,h,w)]
            if bench=='ScanPair':
                actual={'guarded':'policy','legacy':'legacy','affine':'affine','ordinary':'ordinary'}[m['selected']]
                for name,vals in [(actual,auto),('policy',locked),('ordinary',base),('wave',ew)]:
                    expected=np.array([float(r[name+'_vox'] or 'nan') for r in records])
                    np.testing.assert_allclose(vals,expected,atol=1e-6,rtol=1e-6,equal_nan=True)
            for j,r in enumerate(records):
                if bench=='HARMOS' and not valid[j]: continue
                group='mesh' if r.get('kind')=='mesh' else 'volume' if bench=='ScanPair' else kind
                rows.append(dict(benchmark=bench,subset=group,scroll=s,study=info['study'],source=a,target=c,
                    csv_line=indices[j],site=r.get('id',''),valid=int(valid[j]),pitch_um=m['pitch_um'],
                    gate=m['decision'],region=r.get('region',''),wave_weight=pol.wave_weight[j],
                    ordinary=base[j],wave=ew[j],guarded=locked[j],release=auto[j],harmos=e[j]))
assert len(set(r['scroll'] for r in rows))==17
write('errors.csv',[{k:('' if isinstance(v,float) and np.isnan(v) else v) for k,v in r.items()} for r in rows])
result=[]
for bench,group in [('ScanPair','volume'),('ScanPair','mesh'),('HARMOS','block'),('HARMOS','phase'),('HARMOS','piece')]:
    sub=[r for r in rows if r['benchmark']==bench and r['subset']==group]
    for which in ['all','primary','8.640 um','9.362 um','periodic-gate','periodic-full-weight','periodic-zero-weight']+sorted(set(r['scroll'] for r in sub)):
        part=[r for r in sub if which=='all' or r['scroll']==which or f"{r['pitch_um']:.3f} um"==which or (which=='primary' and r['study']=='primary')
              or (which=='periodic-gate' and r['gate']=='periodic')
              or (which=='periodic-full-weight' and r['gate']=='periodic' and r['wave_weight']==1)
              or (which=='periodic-zero-weight' and r['gate']=='periodic' and r['wave_weight']==0)]
        if not part: continue
        line=dict(benchmark=bench,subset=group,selection=which,pairs=len(set(r['scroll'] for r in part)),
                  attempts=len(part),references=sum(r['valid'] for r in part))
        methods=['ordinary','wave','guarded','release','harmos']
        print(bench,group,which,len(part),line['references'],end=' ')
        for method in methods:
            x=np.array([r[method] for r in part])
            assert np.isfinite(x).sum()==line['references']
            hits=int((x<=1).sum())
            med,p90,p95=np.nanpercentile(x,[50,90,95])
            line[method+'_hits']=hits
            line[method+'_half']=int((x<=0.5).sum())
            for stat,v in [('median',med),('p90',p90),('p95',p95)]: line[method+'_'+stat]=round(v,6)
            print(f'{method} {hits} {med:.3f}/{p90:.3f}',end='  ')
        h=np.array([r['harmos'] for r in part])
        s=np.array([r['release'] for r in part])
        line['harmos_closer']=int((h<s).sum())
        line['release_closer']=int((s<h).sum())
        line['harmos_only_hits']=int(((h<=1)&(s>1)).sum())
        line['release_only_hits']=int(((s<=1)&(h>1)).sum())
        wave=np.array([r['wave'] for r in part])
        line['harmos_closer_than_wave']=int((h<wave).sum())
        line['wave_closer_than_harmos']=int((wave<h).sum())
        line['harmos_only_vs_wave']=int(((h<=1)&(wave>1)).sum())
        line['wave_only_vs_harmos']=int(((wave<=1)&(h>1)).sum())
        print(line['harmos_closer'],line['release_closer'])
        result.append(line)
write('summary.csv',result)
