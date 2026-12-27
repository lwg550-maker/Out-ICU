"""Development-only, descriptive attribution. No training, no field selection."""
from pathlib import Path
import json,sys,importlib.util,pickle,hashlib
import numpy as np,pandas as pd
O=Path(__file__).resolve().parent;R=O.parent;B=R.parent
sys.path[:0]=[str(R/'temporal11'),str(R/'shap11')]
import transfer as engine
import analyze as compact
p=B/'manuscript/clinical_revision_2026-11-25/shap/compare_gbst_shap.py'
s=importlib.util.spec_from_file_location('prior_methods',p);old=importlib.util.module_from_spec(s);s.loader.exec_module(old)
hist=old.original_shap();hist.OUT=old.OUT=O
sha=compact.hashfile;read=compact.jsonread
cp=read(R/'shap11/RECEIPT.json');lockfile=R/'temporal11/LOCK.json';lock=read(lockfile)
assert cp['status']=='PASS' and sha(lockfile)==cp['lock_sha256'] and sha(old.ORIGINAL/'analyze_shap.py')==cp['historical_SHAP_code_sha256']
idx=pd.read_csv(B/'data/cohort_correction_20261105/DEVELOPMENT_C2_RAW.csv',usecols=compact.IDS).set_index(compact.IDS,verify_integrity=True).index
bg=hist.background_indices(len(idx)); ref=old.ORIGINAL/'private_data/BACKGROUND_ROWS.csv'; bb=pd.read_csv(ref)
assert len(idx)==idx.get_level_values(0).nunique()==2838 and sha(ref)==cp['background_rows_sha256'] and np.array_equal(bg,bb.row_index) and idx[bg].equals(bb.set_index(compact.IDS).index)
def load_source(p):
 assert sha(B/p)==cp['development_sources'][p]
 t=pd.read_csv(B/p).set_index(compact.IDS,verify_integrity=True)
 assert len(t)==len(idx) and idx.isin(t.index).all()
 t=t.reindex(idx).astype(object);return t.where(t.notna(),None).to_dict('records')
core,ext=[load_source(p) for p in ('Renew/private/DEVELOPMENT_CORE.csv','Renew/private/DEVELOPMENT_EXT156.csv')]
reg=read(R/'compact_gbst/MANUAL_REGISTRY.json')['groups'];exreg=hist.read_csv(B/'config/EXTENDED_REPRESENTATION_SPEC.csv')
sg=pd.read_csv(R/'shap11/SHAP_GROUP_SUMMARY.csv');sc=pd.read_csv(R/'shap11/SHAP_COLUMN_SUMMARY.csv')
cmap=dict(zip(sc.design_column,sc.group)); assert list(sc.design_column)==cp['design_order'] and set(cmap.values())==set(sg.group)
alias={'initial_gcs':'initial_gcs_total','spo2_last':'spo2','wbc_absolute_last':'wbc_absolute','bun_last':'bun','inr_last':'inr'}
clinical=[]; columns=[];diags={}; bindings={}
for name in ('M1_GBST','M2_GBST'):
 item=lock['models'][name];f=B/item['path'];assert sha(f)==item['sha256'];bindings[name]=item['sha256']
 z=pickle.loads(f.read_bytes()); pp=z['preprocessor']; est=z['model']['backend'];cols=pp['final_columns']
 assert pp['training_n']==len(idx) and pp['model_family']=='GBST' and pp['training_indices']==list(range(len(idx)))
 x=np.asarray(engine.dp.transform_preprocessor(pp,engine.design(core,z['core_design_parameters']),ext if name=='M2_GBST' else None,list(range(len(idx)))),dtype=float)
 assert x.shape==(len(idx),est.n_features_in_) and len(cols)==x.shape[1] and np.isfinite(x).all()
 groups=old.group_spec(cols,reg,exreg);groups['terminal_gcsm']=('Last GCS-M and assessment timing',*groups['terminal_gcsm'][1:])
 hist.validate_backend(est)
 phi,base,diagn=old.explain_native(hist,est,x,bg);diags[name]={**diagn,'base':float(base),'groups':len(groups),'design_columns':len(cols)}
 rr=old.rank_groups(name,cols,phi,groups,cmap);clinical.extend(rr)
 for g,(_,_,cs) in groups.items():
  for c in cs:columns.append(dict(model=name,group_id=g,design_column=c,**compact.stats(phi[:,cols.index(c)])))
 for row in rr:
  if row['compact_group']:assert alias.get(row['compact_group'],row['compact_group'])==row['group_id']
for a in sg.itertuples():
 clinical.append(dict(model='GBST_11',rank=a.rank,group_id=alias.get(a.group,a.group),label=a.label,source='compact',design_columns=a.design_columns,n=a.n,mean_abs_shap=a.mean_abs_shap,mean_signed_shap=a.mean_signed_shap,compact_match='exact',compact_group=a.group,compact_retained_columns=a.design_columns))
for _,a in sc.iterrows():
 a=a.to_dict();g=a.pop('group');columns.append(dict(model='GBST_11',group_id=alias.get(g,g),**a))
df=pd.DataFrame(clinical);df['within_model_fraction']=df.mean_abs_shap/df.groupby('model').mean_abs_shap.transform('sum')
assert not df.duplicated(['model','group_id']).any()
df.to_csv(O/'SHAP_three_models.csv',index=False);pd.DataFrame(columns).to_csv(O/'SHAP_design_columns.csv',index=False)
(O/'SHAP_receipt.json').write_text(json.dumps(dict(status='PASS',diagnostics=diags,development=2838,background=200,seed=cp['background_seed'],bindings={**bindings,'GBST_11':cp['model_sha256']},compact_reused=True,compact_summary_sha256=sha(R/'shap11/SHAP_GROUP_SUMMARY.csv'),shared_background_sha256=sha(ref),output_sha256=sha(O/'SHAP_three_models.csv'),source_sha256=sha(__file__),old_comparison_method_sha256=sha(p),scale='raw log-relative hazard',grouping='sum signed columns per patient, then mean absolute; later-era data not used'),indent=2))
print(df[df['rank']<=5][['model','rank','group_id','mean_abs_shap']].to_string(index=False))
