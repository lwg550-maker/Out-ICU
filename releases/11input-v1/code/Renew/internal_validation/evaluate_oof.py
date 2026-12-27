"""Evaluate completed Renew predictions only. From this directory: python -B evaluate_oof.py."""
import os,sys,json,hashlib,csv,traceback
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
for k in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS','NUMEXPR_NUM_THREADS'):os.environ[k]='1'
import numpy as np
import pandas as pd
H=Path(__file__).resolve().parent; R=H.parent; B=R.parent; F=R/'main_fit'
D=B/'data/cohort_correction_20261105'
sys.path.insert(0,str(B/'src'))
from project_b import development_bootstrap as boot, development_postfit as post, development_calibration as cal
from project_b.a5_common import make_surv180
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def read(p):return json.loads(p.read_bytes())
def put(p,obj):
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,allow_nan=False),encoding='utf8');tmp.replace(p)
def inputs():
    mf=read(F/'MANIFEST.json');finger=digest(mf)
    assert read(F/'FIT_RECEIPT.json')['status']=='RECONCILED' and read(F/'supervision/main/FINAL_STOPPED.json')['outcome']=='SUCCESS'
    for p in [D/'DEVELOPMENT_INDEX_OUTCOME.csv',D/'OUTER_FOLD_ASSIGNMENTS.csv']+[B/'src/project_b'/n for n in ('development_postfit.py','development_bootstrap.py','development_calibration.py')]:
        assert sha(p)==mf['files'][p.relative_to(B).as_posix()]
    ix=['subject_id','hadm_id'];y=pd.read_csv(D/'DEVELOPMENT_INDEX_OUTCOME.csv').set_index(ix)
    df=pd.read_csv(D/'OUTER_FOLD_ASSIGNMENTS.csv').set_index(ix).loc[y.index]
    assert len(y)==y.index.get_level_values(0).nunique()==2838 and y.death_90d.sum()==359 and y.death_180d.sum()==435
    t,e=make_surv180(y.astype(object).where(y.notna(),None).to_dict('records'))
    arrays={s:np.full((10,len(y),2),np.nan) for s in boot.REQUIRED_STREAMS}
    hashes={};cover=np.zeros((10,len(y)),int)
    for r in range(1,11):
        for j in range(1,6):
            tag=f'outer_repeat={r}|outer_fold={j}';p=F/'contexts'/hashlib.sha256(tag.encode()).hexdigest()/'CONTEXT.json'
            z=read(p);q=z['payload']
            assert tag==z['context']==q['context'] and z['fingerprint']==finger and digest(q)==z['sha256']
            hashes[tag]=z['sha256'];i=y.index.get_indexer([tuple(v) for v in q['target_ids']])
            assert len(i)==len(set(i)) and (i>=0).all() and (df.iloc[i][f'repeat_{r}_fold']==j).all()
            cover[r-1,i]+=1
            for m in boot.MODELS:
                a=q['models'][m]
                for suffix,v in [('native',a['refit']['native_risks']),('recal',a['recalibrated_risks'])]:
                    v=np.asarray(v,float);assert v.shape==(len(i),2) and np.isfinite(v).all() and ((v>=0)&(v<=1)).all()
                    if suffix=='native':assert (v[:,0]<=v[:,1]).all()
                    arrays[m+'_'+suffix][r-1,i]=v
    assert (cover==1).all()
    return arrays,dict(time=np.array(t),event=np.array(e),death_90d=y.death_90d.values,death_180d=np.array(e)),dict(run=finger,contexts=hashes,order=digest(y.index.tolist()),spec=sha(B/'config/BOOTSTRAP_SPEC.json'),evaluator=sha(Path(__file__)))
def authorized(root):
    if Path(root).resolve()!=B or not bound:raise PermissionError('evaluation outside verified Renew archive')
    return True
def init():
    global arrays,outcome,spec,bound
    m=read(H/'EVALUATION_BINDING.json');p=H/'private_oof.npz';assert sha(p)==m['archive']
    with np.load(p,allow_pickle=False) as z:
        arrays={k:z[k] for k in boot.REQUIRED_STREAMS};outcome={k:z[k] for k in ('event','time','death_90d','death_180d')}
    bound=digest(m);spec=read(B/'config/BOOTSTRAP_SPEC.json');assert sha(B/'config/BOOTSTRAP_SPEC.json')==m['spec']
    cal._authorize=authorized
def one(j):
    p=H/'draws'/f'{j:04}.json';indices=boot.attempt_indices(len(outcome['event']),attempt_id=j,spec=spec)
    if p.exists():
        z=read(p);assert z['binding']==bound and z['sha256']==digest(z['payload']) and z['payload']['draw']==digest(indices)
        return z['payload']
    try:vals=boot.compute_development_attempt(arrays,outcome,indices,str(B));fail=[]
    except (ValueError,RuntimeError,FloatingPointError,np.linalg.LinAlgError) as ex:vals={};fail=[str(ex)]
    row=dict(attempt_id=j,outputs=vals,failures=fail,draw=digest(indices))
    put(p,dict(binding=bound,payload=row,sha256=digest(row)));return row
def table(points,intervals,dest):
    rows=[]
    for k,x in points['mean_metrics_and_paired_differences'].items():
        kind,name,h,metric=k.split('|');lo,hi=intervals.get(k,(None,None))
        rows.append([kind,name.replace('M0','M1_EN'),h,metric,x['value'],lo,hi])
    pd.DataFrame(rows,columns=['type','model_or_contrast','days','metric','estimate','lower95','upper95']).to_csv(dest,index=False)
def main():
    arrays_,outcome_,bindings=inputs()
    archive=H/'private_oof.npz';mpath=H/'EVALUATION_BINDING.json'
    if mpath.exists():
        m=read(mpath);assert all(m[k]==v for k,v in bindings.items()) and sha(archive)==m['archive']
    else:
        np.savez(archive,**arrays_,**outcome_);put(mpath,dict(**bindings,archive=sha(archive)))
    init();(H/'draws').mkdir(exist_ok=True)
    pp=H/'POINT_ESTIMATES.json'
    if not pp.exists():put(pp,post.point_estimates(arrays,outcome,B))
    pts=read(pp);assert pts['status']=='PASS'
    table(pts,{},H/'point_estimates.csv')
    def attempts(pool):
        j=1;valid=0
        while valid<2000 and j<=2200:
            count=min(24,2000-valid,2201-j)
            for row in pool.map(one,range(j,j+count)):
                valid+=not bool(row['failures']);j+=1
                if j%12==1:put(H/'STATUS.json',dict(status='RUNNING',attempted=j-1,valid=valid,target=2000))
                yield row
    put(H/'STATUS.json',dict(status='RUNNING',target=2000,point_estimates='PASS'))
    with ProcessPoolExecutor(max_workers=8,initializer=init) as pool:
        result=boot.select_global_common_valid(attempts(pool),target_valid=2000,maximum_attempts=2200,required_outputs=boot.required_output_keys())
    result.pop('retained_outputs',None);put(H/'BOOTSTRAP.json',result)
    if result['status']=='PASS':
        table(pts,result['intervals'],H/'formal_internal_validation.csv')
    put(H/'STATUS.json',dict(status=result['status'],attempted=result['attempted_n'],valid=len(result['common_valid_ids']),rejections=len(result['rejections']),main_models_retrained=0))
if __name__=='__main__':
    try:main()
    except BaseException:
        put(H/'ERROR.json',dict(error=traceback.format_exc()));raise
