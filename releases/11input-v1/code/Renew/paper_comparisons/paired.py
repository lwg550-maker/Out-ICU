"""Re-evaluate aligned saved OOF risks; never fit a prognostic model."""
import sys,os,json,hashlib
from pathlib import Path
for k in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[k]='1'
import numpy as np,pandas as pd
from sklearn.metrics import roc_auc_score
O=Path(__file__).resolve().parent;R=O.parent;B=R.parent;H=R/'internal_validation';D=B/'data/cohort_correction_20261105'
sys.path.insert(0,str(H));import evaluate_oof as ev
read=ev.read;sha=lambda p:ev.sha(Path(p));digest=ev.digest
oldpath=B/'dev2838_comparison/private_oof.npz';old=np.load(oldpath)
proofpath=B/'audit/cohort_correction_20261105/main_run_v1/postfit/OOF_PREDICTIONS.json'
d=read(proofpath);ix=pd.MultiIndex.from_tuples([tuple(map(int,i)) for i in d['ids']]);order=pd.read_csv(D/'DEVELOPMENT_INDEX_OUTCOME.csv').set_index(['subject_id','hadm_id']).index
assert len(ix)==len(order)==ix.get_level_values(0).nunique()==2838
perm=ix.get_indexer(order);assert (perm>=0).all() and len(set(perm))==len(ix)
assert np.max(abs(np.array(d['predictions']['M0_native'])-old['p'][2]))<1e-7
del d
bind=read(H/'EVALUATION_BINDING.json'); assert bind['archive']==sha(H/'private_oof.npz') and bind['order']==digest(order.tolist())
status=read(H/'STATUS.json');assert status['status']=='PASS'
fold=pd.read_csv(D/'OUTER_FOLD_ASSIGNMENTS.csv').set_index(['subject_id','hadm_id']).loc[order];mf=read(R/'main_fit/MANIFEST.json')
assert sha(D/'OUTER_FOLD_ASSIGNMENTS.csv')==mf['files'][(D/'OUTER_FOLD_ASSIGNMENTS.csv').relative_to(B).as_posix()]
checks=pd.read_csv(B/'dev2838_comparison/checks.csv').set_index(['repeat','fold','model_index'])
new=np.load(H/'private_oof.npz');p=np.concatenate((old['p'][:2][:,:,perm,:],new['M0_native'][None,:,:,:]),axis=0)
y=np.array([new['death_90d'],new['death_180d']]).T;assert np.array_equal(y,old['y'][perm]) and tuple(y.sum(0))==(359,435) and p.shape==(3,10,2838,2)
for r in range(1,11):
 for j in range(1,6):
  tag=f'outer_repeat={r}|outer_fold={j}';ct=read(R/'main_fit/contexts'/hashlib.sha256(tag.encode()).hexdigest()/'CONTEXT.json')
  q=ct['payload']; assert digest(q)==ct['sha256']==bind['contexts'][tag]
  i=order.get_indexer([tuple(x) for x in q['target_ids']]); expected=np.flatnonzero(fold[f'repeat_{r}_fold']==j)
  assert np.array_equal(np.sort(i),expected) and all(checks.loc[(r,j,k),'test_n']==len(i) for k in [0,1])
  assert np.array_equal(p[2,r-1,i],q['models']['M0']['refit']['native_risks'])
assert np.isfinite(p).all() and (p>=0).all() and (p<=1).all() and (p[...,0]<=p[...,1]).all()
ids=read(H/'BOOTSTRAP.json')['common_valid_ids'];assert len(ids)==len(set(ids))==2000
spec=read(B/'config/BOOTSTRAP_SPEC.json');w=np.ones((2001,2838));ref=[]
for k,aid in enumerate(ids,1):
 idx=ev.boot.attempt_indices(2838,attempt_id=aid,spec=spec);row=read(H/'draws'/f'{aid:04}.json');v=row['payload']
 assert row['binding']==digest(bind) and row['sha256']==digest(v) and not v['failures'] and v['draw']==digest(idx)
 w[k]=np.bincount(idx,minlength=2838);ref.append(v['outputs'])
rows=[];err=0.;checked=0.
historical=pd.read_csv(B/'manuscript/reviewer_refinement_20261223/results.csv');formal=pd.read_csv(H/'formal_internal_validation.csv')
for h,day in enumerate((90,180)):
 a=y[:,h];val=[]
 for m in range(3):
  pr=p[m,:,:,h];q=np.clip(pr,1e-6,1-1e-6);auc=[]
  for v in pr:
   neg=np.flatnonzero(a==0);pos=np.flatnonzero(a);neg=neg[np.argsort(v[neg])]
   left,right=[np.searchsorted(v[neg],v[pos],side=s) for s in ('left','right')]
   cs=np.column_stack((np.zeros(len(w)),w[:,neg].cumsum(1)));wp=w[:,pos]
   ar=((cs[:,left]+cs[:,right])*wp).sum(1)/(2*cs[:,-1]*wp.sum(1))
   assert abs(ar[0]-roc_auc_score(a,v))<1e-12;auc.append(ar)
  val.append(dict(Brier=w@((pr-a)**2).mean(0)/len(a),AUC=np.mean(auc,axis=0),log_loss=w@(-a*np.log(q)-(1-a)*np.log1p(-q)).mean(0)/len(a)))
  for key,canonical in [('Brier','brier'),('AUC','time_auc'),('log_loss','logloss')]:
   arr=val[-1][key]
   if m==2:err=max(err,float(np.max(abs(arr[1:]-[x[f'stream|M0_native|{day}|{canonical}'] for x in ref]))))
   else:
    oldrow=historical.query("day==@day and model_or_difference==@name and metric==@key",local_dict={'name':f'C{m}'}).iloc[0];checked=max(checked,abs(arr[0]-oldrow.estimate))
 for m in range(3):
  for j in [None,*range(m)]:
   for key in val[m]:
    arr=val[m][key] if j is None else val[m][key]-val[j][key]
    rows.append([day,f'C{m}' if j is None else f'C{m}-C{j}',key,arr[0],*np.percentile(arr[1:],[2.5,97.5])])
  for key,canon in [('slope','calibration_slope'),('CITL','calibration_intercept')]:
   if m<2:point=historical.query("day==@day and model_or_difference==@name and metric==@key",local_dict={'name':f'C{m}'}).estimate.item()
   else:point=formal.query("days==@day and model_or_contrast=='M1_EN_native' and metric==@canon").estimate.item()
   rows.append([day,f'C{m}',key,point,None,None])
assert err<1e-7 and checked<1e-8
dest=O/'C0_C1_C2_paired.csv';pd.DataFrame(rows,columns=['day','model_or_difference','metric','estimate','low','high']).to_csv(dest,index=False)
receipt=dict(status='PASS',unique_patients=2838,events=[359,435],outer_contexts_verified=50,common_bootstrap_draws_verified=len(ids),reordered_positions=int((perm!=np.arange(len(perm))).sum()),C2_all_draws_max_abs_error=err,C0_C1_point_max_abs_error=checked,older_archive_sha256=sha(oldpath),renew_archive_sha256=bind['archive'],outcome_order_sha256=bind['order'],fold_assignment_sha256=sha(D/'OUTER_FOLD_ASSIGNMENTS.csv'),source_sha256=sha(__file__),output_sha256=sha(dest),refits=0)
(O/'paired_receipt.json').write_text(json.dumps(receipt,indent=2))
