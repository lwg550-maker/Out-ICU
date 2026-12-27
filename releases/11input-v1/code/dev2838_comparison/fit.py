from pathlib import Path
import os,sys,json,warnings
for k in ['OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS']:os.environ[k]='1'
import pandas as pd,numpy as np
from lifelines import CoxPHFitter
from lifelines.exceptions import ConvergenceWarning
warnings.simplefilter('error',ConvergenceWarning)
out=Path(__file__).resolve().parent
base=out.parent
sys.path.insert(0,str(base/'src'))
from project_b.development_preprocessing import generate_c2_design
from project_b.development_en_cox import _efron_loglik_gradient
def read(n):return pd.read_csv(base/'data/cohort_correction_20261105'/f'{n}.csv').set_index(['subject_id','hadm_id'],verify_integrity=True)
d=json.loads((base/'audit/cohort_correction_20261105/main_run_v1/postfit/OOF_PREDICTIONS.json').read_text())
idx=pd.MultiIndex.from_tuples([tuple(map(int,i)) for i in d['ids']])
assert len(idx)==idx.get_level_values(0).nunique()==2838
def get(n):
 a=read(n)
 assert len(a)==2838 and idx.isin(a.index).all()
 return a.reindex(idx)
get('A2_DEVELOPMENT_ID_ALLOWLIST')
f=get('OUTER_FOLD_ASSIGNMENTS')
o=get('DEVELOPMENT_INDEX_OUTCOME')
raw=get('DEVELOPMENT_C2_RAW')
rows=raw.astype(object).where(raw.notna(),None).to_dict('records')
y=o[['death_90d','death_180d']].to_numpy(int)
e=y[:,1]
t=np.array(d['outcomes']['time'],float)
assert list(y.sum(0))==[359,435] and np.array_equal(e,d['outcomes']['event']) and np.array_equal(y[:,0],d['outcomes']['death_90d'])
assert np.allclose(t,np.where(e,o.death_days_after_t0,180)) and np.array_equal((t<=90)&(e==1),y[:,0])
p=np.full((3,10,2838,2),np.nan)
ref=np.array(d['predictions']['M0_native'])
checks=[]
for r in range(10):
 fold=f[f'repeat_{r+1}_fold'].values
 assert set(fold)==set(range(1,6))
 for j in range(1,6):
  b=fold==j;a=~b
  x=np.array(generate_c2_design(rows,np.flatnonzero(a).tolist())[0])
  x=(x-x[a].mean(0))/x[a].std(0)
  for m,k in enumerate([4,11,20]):
   z=x[a,:k]
   df=pd.DataFrame(z,columns=[f'x{i}' for i in range(k)])
   fit=CoxPHFitter(penalizer=1e-4*e[a].mean()/z.std(0,ddof=1)**2).fit(df.assign(T=t[a],E=e[a]),'T','E',fit_options=dict(step_size=.25,precision=1e-14,r_precision=1e-15,max_steps=1000))
   beta=fit.params_.values
   g=abs(_efron_loglik_gradient(beta,z,t[a],e[a])[1]/e[a].sum()-1e-4*beta).max()
   assert g<1e-5,g
   h=fit.baseline_cumulative_hazard_.reindex([90,180],method='ffill').values.ravel()
   p[m,r,b]=1-np.exp(-np.exp((x[b,:k]-z.mean(0))@beta)[:,None]*h)
   checks.append([r+1,j,m,b.sum(),g])
  err=np.max(abs(p[2,r,b]-ref[r,b]))
  assert err<1e-7,err
 print(r+1,flush=True)
assert ((p>=0)&(p<=1)).all() and (p[...,0]<=p[...,1]).all()
print('max error',abs(p[2]-ref).max())
pd.DataFrame(checks,columns=['repeat','fold','model_index','test_n','gradient']).to_csv(out/'checks.csv',index=False)
np.savez_compressed(out/'private_oof.npz',p=p,y=y,max_error=abs(p[2]-ref).max())
