"""Exact development-only additive explanation of locked Renew compact11. Run with -B."""
import hashlib, importlib.util, importlib.metadata, json, os, pickle, platform, sys, time
from pathlib import Path
import numpy as np
import pandas as pd

OUT=Path(__file__).resolve().parent
R=OUT.parent; B=R.parent; PRIVATE=OUT/'private'
HIST=B/'manuscript/final_corrected_2026-11-06'
sys.path.insert(0,str(R/'compact_gbst'))
import compact_revision as cr

LABELS={'age':'Age','charlson':'Prior Charlson index','terminal_gcsm':'Last GCS-M and assessment age','wpr':'Paired WBC-to-platelet ratio','initial_gcs':'Early total GCS','spo2_last':'Last oxygen saturation','wbc_absolute_last':'Last WBC count','bun_last':'Last blood urea nitrogen','inr_last':'Last INR'}
IDS=['subject_id','hadm_id']
def hashfile(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def jsonread(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def checked(p,h):
    if hashfile(p)!=h:raise ValueError(f'Binding failed: {p.name}')
def dump(name,x):
    (OUT/name).write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf8')
def stats(v):
    v=np.asarray(v);return dict(mean_abs_shap=float(np.abs(v).mean()),mean_signed_shap=float(v.mean()),q025=float(np.quantile(v,.025)),median_shap=float(np.median(v)),q975=float(np.quantile(v,.975)),positive_n=int((v>0).sum()),negative_n=int((v<0).sum()),zero_n=int((v==0).sum()),n=len(v))
def frame(p,idx,cols):
    t=pd.read_csv(p,usecols=list(dict.fromkeys([*IDS,*cols]))).set_index(IDS,verify_integrity=True)
    if len(t)!=len(idx) or not t.index.difference(idx).empty:raise ValueError('Development cohort mismatch')
    t=t.reindex(idx);return t.astype(object).where(t.notna(),None).to_dict('records')
def main():
    start=time.monotonic(); PRIVATE.mkdir(exist_ok=True)
    lockfile=R/'temporal11/LOCK.json'; tr=jsonread(R/'temporal11/RECEIPT.json');checked(lockfile,tr['lock'])
    lock=jsonread(lockfile); assert tr['status']=='PASS' and lock['primary']=='compact11_native'
    entry=lock['models']['compact11']; modelpath=B/entry['path'];checked(modelpath,entry['sha256'])
    for f,h in lock['prediction_methods'].items():checked(B/f,h)
    z=pickle.loads(modelpath.read_bytes()); pp=z['preprocessor']; backend=z['model']['backend']; d=lock['definitions']['compact11']
    assert cr.en.digest(pp)==d['preprocessor_sha256'] and cr.en.digest([z['model']['baseline_event_times'],z['model']['baseline_cumulative_hazard']])==d['baseline_sha256']
    assert pp['final_columns']==d['design_order'] and z['manual_fields']==d['manual_fields'] and len(z['manual_fields'])==11
    assert pp['groups']==d['training_groups'] and z['selected_candidate']==d['candidate']
    files=jsonread(R/'main_fit/MANIFEST.json')['files']
    hist_file=HIST/'analyze_shap.py';spec=importlib.util.spec_from_file_location('old_exact_shap',hist_file)
    hist=importlib.util.module_from_spec(spec); spec.loader.exec_module(hist);hist.OUT=OUT;hist.ROOT=B
    hist.validate_backend(backend)
    idx=pd.read_csv(B/'data/cohort_correction_20261105/DEVELOPMENT_C2_RAW.csv',usecols=IDS).set_index(IDS,verify_integrity=True).index
    assert len(idx)==2838 and idx.get_level_values(0).is_unique
    bg=hist.background_indices(len(idx)); bgh=HIST/'private_data/BACKGROUND_ROWS.csv'; bgold=pd.read_csv(bgh)
    assert np.array_equal(bg,bgold.row_index) and idx[bg].equals(bgold.set_index(IDS).index)
    rec=[];source={}
    for typ,filename in [('core','DEVELOPMENT_CORE.csv'),('extension','DEVELOPMENT_EXT156.csv')]:
        rel='Renew/private/'+filename; checked(B/rel,files[rel]);source[rel]=files[rel]
        cols=[c for g in pp['groups'] if g['source']==typ for c in g['raw_columns']]
        rec.append(frame(B/rel,idx,cols))
    rows=cr.rows(*rec,{'groups':pp['groups']}); prep=cr.modules()[0]
    x=prep.transform_preprocessor(pp,rows);cols=pp['final_columns'];groups=pp['selected_group_ids']
    assert x.shape==(2838,13) and set(groups)==set(LABELS)
    indices={g:[cols.index(c) for c in pp['group_columns'][g]] for g in groups}
    assert all(indices.values()) and sorted(sum(indices.values(),[]))==list(range(len(cols)))
    print('Bindings, background and design verified; explaining %d original trees'%len(backend.estimators_),flush=True)
    phi,base,diag=hist.explain_existing(backend,x,bg)
    grouped=hist.aggregate_groups(phi,indices);score=backend.predict(x)
    ge=float(np.max(np.abs(grouped.sum(1)-phi.sum(1)))); add=float(np.max(np.abs(base+grouped.sum(1)-score)))
    assert np.isfinite(grouped).all() and ge<1e-12 and add<1e-6
    summary=pd.DataFrame([dict(group=g,label=LABELS[g],design_columns=';'.join(pp['group_columns'][g]),**stats(grouped[:,i])) for i,g in enumerate(groups)]).sort_values('mean_abs_shap',ascending=False)
    summary.insert(0,'rank',np.arange(1,len(summary)+1));summary.to_csv(OUT/'SHAP_GROUP_SUMMARY.csv',index=False)
    pd.DataFrame([dict(design_column=cols[i],group=g,**stats(phi[:,i])) for g in groups for i in indices[g]]).to_csv(OUT/'SHAP_COLUMN_SUMMARY.csv',index=False)
    pd.DataFrame(grouped,columns=groups).rename_axis('row_index').reset_index().melt('row_index',var_name='group',value_name='shap').to_csv(PRIVATE/'SHAP_GROUP_LONG.csv',index=False)
    np.savez_compressed(PRIVATE/'SHAP_COLUMNS.npz',row_index=np.arange(len(idx)),columns=np.array(cols),phi=phi,raw_score=score,base=base)
    motor=pd.DataFrame(dict(row_index=np.arange(len(idx)),selected_gcsm=[r['selected_gcsm'] for r in rows],assessment_age_hours=[r['gcsm_assessment_age_hours'] for r in rows],group_shap=grouped[:,groups.index('terminal_gcsm')],score_shap=phi[:,cols.index('selected_gcsm')],assessment_age_shap=phi[:,cols.index('gcsm_assessment_age_hours')],unassessable_shap=phi[:,cols.index('gcsm_unassessable')]))
    motor.to_csv(PRIVATE/'GCSM_DEPENDENCE.csv',index=False)
    m=[]
    for key,tab in motor.groupby('selected_gcsm',dropna=False):
        for name in ['group_shap','score_shap','assessment_age_shap','unassessable_shap']:
            m.append(dict(motor_score='unassessable' if pd.isna(key) else str(int(key)),component=name,**stats(tab[name])))
    pd.DataFrame(m).to_csv(OUT/'GCSM_BY_SCORE.csv',index=False)
    dump('RECEIPT.json',dict(status='PASS',model='compact11_native',output='raw Cox log-relative-hazard score',lock_sha256=tr['lock'],development_sources=source,model_sha256=entry['sha256'],preprocessor_sha256=d['preprocessor_sha256'],baseline_sha256_verified=d['baseline_sha256'],input_count=11,manual_fields=d['manual_fields'],design_order=cols,development_n=len(idx),groups=groups,clinical_group_count=len(groups),background_n=len(bg),background_seed=hist.SEED,background_identity_matches_corrected_analysis=True,background_rows_sha256=hashfile(bgh),historical_SHAP_code_sha256=hashfile(hist_file),analysis_source_sha256=hashfile(__file__),method='exact interventional TreeSHAP per tree on preprocessed design, learning-rate-weighted sum',base=float(base),max_columns_vs_group_sum_error=ge,max_grouped_reconstruction_error=add,diagnostics=diag,software={n:importlib.metadata.version(n) for n in ['numpy','pandas','shap','scikit-learn','scikit-survival','scipy','numba','llvmlite']},python=platform.python_version(),temporal_patient_data_accessed=False,fitting_performed=False,elapsed_seconds=time.monotonic()-start))
    print(summary[['rank','group','mean_abs_shap']].to_string(index=False),flush=True)
if __name__=='__main__': main()
