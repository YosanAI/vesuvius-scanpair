import numpy as np
import sys, json
from pathlib import Path
S,H=[Path(x).resolve() for x in sys.argv[1:3]]
sys.path[:0]=[str(S/'src'),str(H)]
from scanpair.reconstruction import get_map,predict
from scanpair.reconstruction_model import evaluate,support
from align import Transform
m=get_map('20250521151220','20261223155235')
T=Transform(H/'transforms/PHerc1447/20261223155235-to-20250521151220/transform.json')
profiles={}
for r in (300,1200,2000,2700):
 for deg in (0,90,180,270):
    a=np.deg2rad(deg)
    z=np.arange(9000,11101,10)
    p=np.column_stack([np.full_like(z,4171.5+r*np.cos(a),dtype=float), np.full_like(z,4171.5+r*np.sin(a),dtype=float),z])
    camp=predict(p,m,'campbell').xyz[:,2]
    w=evaluate(p,m['methods']['periodic'])[:,2]-camp
    h=T(p)[:,2]-camp
    s=predict(p,m).xyz[:,2]-camp
    g=predict(p,m,'guarded')
    v=g.xyz[:,2]-camp
    print(r,deg,[tuple(np.round([x.min(),x.max()],2)) for x in (w,h,s,g.wave_weight)], np.round(np.corrcoef(w,h)[0,1],3))
    profiles[str(r)+'-'+str(deg)]={k:y.round(6).tolist() for k,y in dict(wave=w,harmos=h,release=s,guarded=v).items()}
Path('profiles.json').write_text(json.dumps(profiles))
