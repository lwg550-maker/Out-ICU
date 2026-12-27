"""Two explicit steps: freeze development artifacts, then score the reserved era."""
import ast,sys,os,pickle,json,hashlib,math,random,uuid
from pathlib import Path
from functools import lru_cache,partial
H=Path(__file__).resolve().parent;R=H.parent;B=R.parent
sys.path[:0]=[str(R/'compact_gbst'),str(R),str(B/'src')]
import compact_revision as cr
import renew_engine as en
import numpy as np,pandas as pd
from project_b.a5_common import make_surv180
from project_b.a5_m0_cox import predict_native_risk
from project_b.a5_calibration import apply_recalibrator
import development_preprocessing as dp
SOURCE=B/'tools/research_release_20261106/temporal_release.py'
FULL=('M0','M1_RSF','M1_GBST','M2_EN','M2_RSF','M2_GBST')
STREAMS=tuple(m+'_'+s for m in FULL for s in ('native','recal'))+('compact11_native','compact14_native')
GRID=(.1,.25,.5,.75,.9)
CONSTANTS=dict(master_seed=2026110602,namespace='TEMPORAL20261106',primary_compact=11,backup_compact=14,common_validity='GLOBAL_COMMON_VALID',target_valid=2000,maximum_attempts=2200)
# Import only original evaluation functions; never execute original output-directory initializer.
tree=ast.parse(SOURCE.read_text(encoding='utf8').replace('compact10','compact11').replace('compact14-v-10','compact14-v-11'))
names='canonical digest read_json save save_bytes _triplet_body evaluation_triplet salvage_calibration_components benefit validate_predictions validate_cohort draw_indices bootstrap _bootstrap comparisons required_keys compute_metrics csv_rows write_csv metric_outputs'.split()
body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names];assert len(body)==len(names)
exec(compile(ast.Module(body=body,type_ignores=[]),str(SOURCE),'exec'),globals())
def lock():
    fp=cr.bind();run=R/'compact_gbst/run'
    assert read_json(run/'STATUS.json')['stage']=='COMPLETE'
    dirid=hashlib.sha256(b'full_development').hexdigest()
    cdir=run/'contexts'/dirid[:20];res=read_json(cdir/'RESULT.json');q=res['payload']
    assert en.digest(q)==res['sha256'] and q['fp']==fp and q['label']=='full_development'
    main=R/'main_fit/contexts'/dirid;cm=read_json(main/'CONTEXT.json')
    assert en.digest(cm['payload'])==cm['sha256'] and cm['fingerprint']==en.ACTIVE
    pack={};side={};specs={}
    def item(p,sha):
        assert p.resolve().is_relative_to(R) and en.sha(p)==sha
        return dict(path=p.relative_to(B).as_posix(),sha256=sha)
    for m in FULL:
        r=cm['payload']['models'][m]['refit'];pack[m]=item(main/r['model_file'],r['model_sha256']);s=r['calibration_sidecar'];side[m]=item(main/s['path'],s['sha256'])
    for k in ('11','14'):
        r=q['budgets'][k];n='compact'+k;p=cdir/r['package']['file'];pack[n]=item(p,r['package']['sha256'])
        z=pickle.loads(p.read_bytes());pp=z['preprocessor']
        assert z['manual_fields']==r['manual_fields'] and len(z['manual_fields'])==int(k) and pp['training_n']==2838
        specs[n]=dict(manual_fields=z['manual_fields'],design_order=pp['final_columns'],training_groups=pp['groups'],candidate=z['selected_candidate'],preprocessor_sha256=en.digest(pp),gcsm_medians=pp['gcsm_medians'],baseline_sha256=en.digest([z['model']['baseline_event_times'],z['model']['baseline_cumulative_hazard']]))
    result=dict(status='LOCKED_BEFORE_RENEW_TEMPORAL_EVALUATION',scope='same-center temporal evaluation only; no fitting or input selection',primary='compact11_native',backup='compact14_native',models=pack,sidecars=side,definitions=specs,main_fp=en.ACTIVE,compact_fp=fp,code_sha=en.sha(Path(__file__)),metric_source_sha=en.sha(SOURCE),prediction_methods={str(p.relative_to(B)):en.sha(p) for p in [R/'development_preprocessing.py',R/'compact_gbst/compact_revision.py',B/'src/project_b/compact_preprocessing.py']})
    save(H/'LOCK.json',result)
def design(rows,params):
    tr=ast.parse(Path(dp.__file__).read_text());fn=next(f for f in tr.body if getattr(f,'name',None)=='generate_c2_design')
    a=next(i for i,n in enumerate(fn.body) if isinstance(n,ast.Assign) and getattr(n.targets[0],'id',None)=='ages')
    b=next(i for i,n in enumerate(fn.body) if isinstance(n,ast.AnnAssign) and getattr(n.target,'id',None)=='matrix')
    fn.body[a:b]=ast.parse("knots=params['age_knots'];wpr_median=params['wpr_median'];score_median=params['gcsm_score_median'];lag_median=params['gcsm_age_median']").body
    ns=dict(dp.__dict__,params=params);exec(compile(ast.Module(body=[fn],type_ignores=[]),'<transform only>','exec'),ns)
    x,cols,_=ns['generate_c2_design'](rows,[0]);return [dict(zip(cols,v)) for v in x]
def evaluate():
    l=read_json(H/'LOCK.json');lock() # exact same development-only payload required
    pps=cr.modules()[0];pred={}
    def load(it):
        p=B/it['path'];assert en.sha(p)==it['sha256'];return p
    sp=read_json(B/'config/TEMPORAL_MATERIALIZATION_SPEC.json')['temporal_identity_seal']
    assert en.sha(B/sp['path'])==sp['sha256'].lower()
    seal=[(r['subject_id'],r['hadm_id']) for r in csv_rows(B/sp['path'])]
    assert len(seal)==len(set(i for i,j in seal))==406
    idx=pd.MultiIndex.from_tuples([tuple(map(int,x)) for x in seal]);dev=en.table(en.DATA/'DEVELOPMENT_INDEX_OUTCOME.csv').index
    assert not set(dev.get_level_values(0))&set(idx.get_level_values(0))
    def ordered(p):
        d=en.table(p);assert len(d)==406 and idx.isin(d.index).all()
        d=d.reindex(idx);return d.astype(object).where(d.notna(),None).to_dict('records')
    core=ordered(R/'private/TEMPORAL_CORE.csv');ext=ordered(R/'private/TEMPORAL_EXT156.csv')
    for m,it in l['models'].items():
        z=pickle.loads(load(it).read_bytes());pp=z['preprocessor']
        if m in FULL:
            x=dp.transform_preprocessor(pp,design(core,z['core_design_parameters']),ext if m.startswith('M2') else None,list(range(406)))
        else:
            assert en.digest(pp)==l['definitions'][m]['preprocessor_sha256']
            x=pps.transform_preprocessor(pp,cr.rows(core,ext,{'groups':pp['groups']}))
        a=predict_native_risk(z['model'],x,(90,180));pred[m+'_native']=a
        if m in FULL:
            sc=read_json(load(l['sidecars'][m]));assert sc['model_sha256']==it['sha256']
            pred[m+'_recal']=list(map(list,zip(*[apply_recalibrator(sc['recalibrators'][str(h)],[r[j] for r in a]) for j,h in enumerate((90,180))])))
    validate_predictions(pred,406);save(H/'private_predictions.json',dict(lock=en.sha(H/'LOCK.json'),ids=seal,predictions=pred))
    path='data/temporal/TEMPORAL_INDEX_OUTCOME.csv'
    assert en.sha(B/path)==read_json(B/'audit/temporal/TEMPORAL_MATERIALIZATION_RECEIPT.json')['table_hashes'][path].lower()
    rows=csv_rows(B/path);validate_cohort(rows,seal,dev);t,e=make_surv180(rows)
    y=dict(time=t,event=e,death_90d=[int(r['death_90d']) for r in rows],death_180d=e)
    pt,reg,fail=compute_metrics(pred,y,list(range(406)));save(H/'POINT.json',dict(metrics=pt,failures=fail,events=[sum(y['death_90d']),sum(e)],regressions=reg))
    low=np.array([r['selected_gcsm'] in (1,2,3) for r in core]);sub=[]
    for m in ['compact11_native','compact14_native','M2_GBST_native']:
        for j,h in enumerate((90,180)):
            risk=np.array(pred[m])[low,j];obs=np.array(y[f'death_{h}d'])[low];sub.append(dict(model=m,days=h,n=int(low.sum()),events=int(obs.sum()),observed=float(obs.mean()),predicted=float(risk.mean()),brier=float(np.mean((obs-risk)**2))))
    write_csv(H/'low_gcsm.csv',sub)
    fp=en.digest([en.sha(H/'LOCK.json'),en.sha(H/'private_predictions.json'),en.sha(B/path)])
    s=bootstrap(H/'bootstrap',406,fp,partial(metric_outputs,pred,y),required_keys(),workers=8)
    out=[]
    for key in required_keys():
        kind,name,h,metric=key.split('|');lo,hi=s['intervals'].get(key,[None,None])
        out.append(dict(kind=kind,name=name.replace('M0','M1_EN'),days=h,metric=metric,estimate=pt.get(key),lower95=lo,upper95=hi))
    write_csv(H/'temporal_results.csv',out);save(H/'RECEIPT.json',dict(status='PASS' if s['status']=='PASS' and not fail else 'INCOMPLETE',valid=s['valid_n'],attempted=s['attempted_n'],point_failures=fail,retrained_models=0,patients=406,lock=en.sha(H/'LOCK.json'),table=en.sha(H/'temporal_results.csv')))
if __name__=='__main__':
    if sys.argv[1]=='lock':lock()
    elif sys.argv[1]=='evaluate':evaluate()
