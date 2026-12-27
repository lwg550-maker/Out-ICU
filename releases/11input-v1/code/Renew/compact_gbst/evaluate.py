"""Development only: compare all three new budgets with the full native GBST."""
import json,math
from concurrent.futures import ProcessPoolExecutor
from collections import Counter
import compact_revision as v
from compact_revision import H,R,B,RUN,en,read,durable_json
import numpy as np,pandas as pd
from project_b import development_calibration as cal,development_bootstrap as boot
OUT=RUN/'validation'
def init():
    global arrays,y,metrics,binding
    v.bind();m=read(OUT/'SOURCE.json');p=OUT/'private_oof.npz';assert en.sha(p)==m['archive']
    binding=en.digest(m);metrics=v.modules()[-1]
    with np.load(p,allow_pickle=False) as z:
        arrays={k:z[k] for k in metrics.STREAMS};y={k:z[k] for k in ('death_90d','death_180d')}
    cal._authorize=en.authorize
def attempt(i):
    idx=boot.attempt_indices(len(y['death_90d']),attempt_id=i,spec=dict(common_validity='GLOBAL_COMMON_VALID',master_seed=2026102405))
    path=OUT/'draws'/f'{i:04}.json'
    if path.exists():
        z=read(path);row=z['payload'];assert z['sha256']==en.digest(row) and row['binding']==binding and row['draw']==en.digest(idx)
        return row
    try:out=metrics.compute_outputs(arrays,y,idx,str(B));error=None
    except (ValueError,RuntimeError,FloatingPointError,np.linalg.LinAlgError) as exc:out={};error=str(exc)
    row=dict(id=i,binding=binding,draw=en.digest(idx),outputs=out,error=error)
    durable_json(path,dict(sha256=en.digest(row),payload=row),exclusive=True);return row
def run():
    fp=v.bind();metrics=v.modules()[-1];OUT.mkdir(exist_ok=True);(OUT/'draws').mkdir(exist_ok=True)
    d=en.table(en.DATA/'DEVELOPMENT_INDEX_OUTCOME.csv');fold=en.table(en.DATA/'OUTER_FOLD_ASSIGNMENTS.csv').loc[d.index]
    iv=R/'internal_validation';m=read(iv/'EVALUATION_BINDING.json')
    assert m['order']==en.digest(d.index.tolist()) and m['archive']==en.sha(iv/'private_oof.npz') and m['run']==en.ACTIVE
    with np.load(iv/'private_oof.npz',allow_pickle=False) as z:
        arrays={'COMPLETE_M2_GBST':z['M2_GBST_native']};y={k:z[k] for k in ('death_90d','death_180d')}
        assert all(np.array_equal(d[k],y[k]) for k in y)
    for b in v.BUDGET:arrays[f'COMPACT_{b}']=np.full((10,len(d),2),np.nan)
    src={};freq={str(b):Counter() for b in v.BUDGET};full=None
    for p in (RUN/'contexts').glob('*/RESULT.json'):
        w=read(p);q=w['payload'];c=q['label'];assert q['fp']==fp and w['sha256']==en.digest(q) and c not in src
        src[c]=w['sha256']
        if c=='full_development':
            full=q['budgets'];continue
        r,j=(int(s.split('=')[1]) for s in c.split('|'));ix=d.index.get_indexer([tuple(a) for a in q['target_ids']])
        assert (ix>=0).all() and len(set(ix))==len(ix) and (fold.iloc[ix][f'repeat_{r}_fold']==j).all()
        for b,k in q['budgets'].items():
            a=arrays['COMPACT_'+b];assert np.isnan(a[r-1,ix]).all()
            a[r-1,ix]=k['risks'];freq[b].update(k['manual_fields'])
    assert len(src)==51 and full is not None
    metrics.validate_inputs(arrays,y)
    durable_json(OUT/'INPUTS.json',dict(full_development=full,outer_selection_counts=freq,outer_contexts=50),exclusive=True)
    np.savez(OUT/'private_oof.npz',**arrays,**y)
    durable_json(OUT/'SOURCE.json',dict(main_archive=m['archive'],archive=en.sha(OUT/'private_oof.npz'),contexts=src,fp=fp),exclusive=True)
    init();point=metrics.point_estimates(arrays,y,str(B));durable_json(OUT/'POINT.json',point,exclusive=True)
    cg=en.table(R/'private/DEVELOPMENT_CORE.csv').loc[d.index];low=cg.selected_gcsm.between(1,3).to_numpy()
    low_rows=[]
    for s,a in arrays.items():
        for hi,h in enumerate((90,180)):
            pred=a[:,low,hi];obs=y[f'death_{h}d'][low];low_rows.append(dict(model=s,days=h,n=int(low.sum()),events=int(obs.sum()),mean_prediction=float(pred.mean()),observed=float(obs.mean()),brier=float(np.mean((pred-obs)**2))))
    pd.DataFrame(low_rows).to_csv(OUT/'low_gcsm_descriptive.csv',index=False)
    good=[];bad=[];i=1
    with ProcessPoolExecutor(max_workers=6,initializer=init) as pool:
        while i<=2200 and len(good)<2000:
            n=min(24,2201-i,2000-len(good))
            for a in pool.map(attempt,range(i,i+n)):
                if not a['error'] and set(a['outputs'])==set(metrics.required_keys()) and all(map(math.isfinite,a['outputs'].values())):good.append(a)
                else:bad.append((a['id'],a['error']))
            i+=n;durable_json(RUN/'STATUS.json',dict(stage='bootstrap',attempted=i-1,valid=len(good)))
    if len(good)!=2000:raise RuntimeError('incomplete joint confidence intervals')
    rows=[]
    for k in metrics.required_keys():
        lo,hi=np.percentile([a['outputs'][k] for a in good],[2.5,97.5])
        kind,name,h,metric=k.split('|');rows.append(dict(kind=kind,model_or_contrast=name,days=h,metric=metric,estimate=point['outputs'][k],lower95=lo,upper95=hi))
    pd.DataFrame(rows).to_csv(OUT/'formal_compact_internal_validation.csv',index=False)
    durable_json(RUN/'STATUS.json',dict(stage='COMPLETE',patients=len(d),fits=9945,outer_contexts=50,full_context=1,valid=2000,attempted=i-1,rejected=bad,output_count=len(rows)),exclusive=False)
