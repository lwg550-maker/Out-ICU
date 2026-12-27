from pathlib import Path
import numpy as np,pandas as pd
from sklearn.metrics import roc_auc_score
import statsmodels.api as sm
out=Path(__file__).resolve().parent
d=np.load(out/'private_oof.npz')
rng=np.random.default_rng(20261223)
n=2838
w=np.vstack([np.ones(n),rng.multinomial(n,np.full(n,1/n),size=2000)])
res=[]
for h,day in enumerate([90,180]):
 y=d['y'][:,h]
 vals=[]
 for m in range(3):
  p=d['p'][m,:,:,h]
  q=np.clip(p,1e-6,1-1e-6)
  slopes=[];ints=[];au=[]
  for v,u in zip(p,q):
   l=np.log(u/(1-u))
   slopes.append(sm.GLM(y,sm.add_constant(l),family=sm.families.Binomial()).fit().params[1])
   ints.append(sm.GLM(y,np.ones(n),offset=l,family=sm.families.Binomial()).fit().params[0])
   neg=np.flatnonzero(y==0);pos=np.flatnonzero(y)
   neg=neg[np.argsort(v[neg])]
   a,b=[np.searchsorted(v[neg],v[pos],side=s) for s in ['left','right']]
   c=np.column_stack([np.zeros(len(w)),w[:,neg].cumsum(1)])
   wp=w[:,pos]
   z=((c[:,a]+c[:,b])*wp).sum(1)/(2*c[:,-1]*wp.sum(1))
   for i in [0,1,2000]:assert abs(z[i]-roc_auc_score(y,v,sample_weight=w[i]))<1e-12
   au.append(z)
  vals.append(np.array([w@((p-y)**2).mean(0)/n,np.mean(au,0),w@(-y*np.log(q)-(1-y)*np.log1p(-q)).mean(0)/n]))
  for key,num in [('slope',slopes),('CITL',ints)]:res.append([day,f'C{m}',key,np.mean(num),None,None])
 for name,arr in [(f'C{i}',v) for i,v in enumerate(vals)]+[(f'C{i}-C{j}',vals[i]-vals[j]) for i,j in [(1,0),(2,1),(2,0)]]:
  for key,v in zip(['Brier','AUC','log_loss'],arr):
   assert np.isfinite(v).all()
   res.append([day,name,key,v[0],*np.percentile(v[1:],[2.5,97.5])])
df=pd.DataFrame(res,columns=['day','model_or_difference','metric','estimate','low','high'])
df.to_csv(out/'results.csv',index=False)
print(df.round(6).to_string(index=False))
