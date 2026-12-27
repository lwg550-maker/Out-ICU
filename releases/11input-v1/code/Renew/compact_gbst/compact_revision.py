"""Renew changes only the motor group, budget 10->11 and local output bindings."""
import os,sys,json,hashlib,types,statistics
from pathlib import Path
for k in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS']:os.environ[k]='1'
H=Path(__file__).resolve().parent;R=H.parent;B=R.parent
sys.path[:0]=[str(R),str(B/'src'),str(B/'audit/cohort_correction_20261105'),str(B/'audit/cohort_correction_20261105/compact_pipeline')]
import renew_engine as en
from project_b import compact_inputs as original
from project_b.compact_storage import encoded
from project_b.m0_recovery_execute import durable_json
from project_b.compact_inputs import selected_manual_fields,ordered_groups,group_columns
from development_preprocessing import C2_COLUMNS
import numpy as np
SRC=B/'src/project_b';RUN=H/'run';BUDGET=(6,11,14)
def read(p):return json.loads(p.read_bytes())
def spec():
    s=original.load_input_spec(B)
    s['budgets']=list(BUDGET);s['schema_version']='renew-compact-ordinal'
    g=next(g for g in s['groups'] if g['kind']=='gcsm')
    score,lag,flag='selected_gcsm','gcsm_assessment_age_hours','gcsm_unassessable'
    g.update(raw_columns=[score,lag,flag],model_columns=[score,lag,flag],manual_fields=[score,lag],manual_field_count=2,
             binary_columns=[flag],manual_field_units={score:'points',lag:'h'},metadata=[],
             source_preparation='Last reliable episode GCS-M known at t0; elapsed hours from event_time.',
             missing_option='Jointly unavailable score and hours, with derived indicator.')
    s['excluded_columns']=[v for v in s['excluded_columns'] if v['column']!='gcsm_freshness_hours']
    assert [c for g in s['groups'] if g['source']=='core' for c in g['model_columns']]==C2_COLUMNS
    assert not any('gcsm_freshness_hours' in g['raw_columns'] for g in s['groups'])
    return s
def _validate_group(row,g):
    if g['kind']!='gcsm':return original._validate_group(row,g)
    v,t,u=[row[k] for k in g['raw_columns']]
    if u not in (0,1) or (v is None)!=(u==1) or (t is None)!=(u==1) or (not u and (v not in range(1,7) or not np.isfinite(t) or t<=0)):raise ValueError('GCS-M temporal/missing state')
def rows(core,ext,s):
    assert len(core)==len(ext)
    out=[]
    for c,e in zip(core,ext):
        r={k:(c if g['source']=='core' else e)[k] for g in s['groups'] for k in g['raw_columns']}
        for g in s['groups']:_validate_group(r,g)
        out.append(r)
    return out
def mod(name,path,changes):
    if name in sys.modules:return sys.modules[name]
    src=path.read_text(encoding='utf8')
    for old,new in changes:
        assert old in src,old
        src=src.replace(old,new)
    m=types.ModuleType(name);m.__file__=str(path);sys.modules[name]=m;exec(compile(src,str(path),'exec'),m.__dict__);return m
def modules():
    pp=mod('renew_cprep',SRC/'compact_preprocessing.py',[
     ('from .compact_inputs','from compact_revision'),('from .development_preprocessing','from development_preprocessing'),
     ("if kind=='gcsm':return [float(v[0]==x) for x in ('4-5','1-3','unassessable')]","if kind=='gcsm':return [state['gcsm_medians'][i] if v[i] is None else float(v[i]) for i in (0,1)]+[float(v[2])]"),
     ('    core={}',"    if any(g['kind']=='gcsm' for g in groups):state['gcsm_medians']=[float(statistics.median(r[k] for r in rows if r[k] is not None)) for k in ('selected_gcsm','gcsm_assessment_age_hours')]\n    core={}")])
    sel=mod('renew_csel',SRC/'compact_selection.py',[('from .compact_preprocessing','from renew_cprep'),('from .','from project_b.'),('BUDGETS=(6,10,14)','BUDGETS=(6,11,14)')])
    run=mod('renew_crun',SRC/'compact_run.py',[('from .compact_selection','from renew_csel'),('from .compact_preprocessing','from renew_cprep'),('from .','from project_b.')])
    metrics=mod('renew_cmetrics',B/'tools/compact_postfit_v1/metrics.py',[('COMPACT_10','COMPACT_11')])
    return pp,sel,run,metrics
def manifest():
    files=[Path(__file__),H/'campaign.py',H/'evaluate.py',R/'renew_engine.py',R/'development_preprocessing.py',R/'main_fit/MANIFEST.json',R/'internal_validation/EVALUATION_BINDING.json',B/'config/COMPACT_MANUAL_INPUT_SPEC.json',B/'tools/compact_postfit_v1/metrics.py',B/'audit/cohort_correction_20261105/compact_pipeline/compact_store.py']
    return dict(inputs={p.relative_to(B).as_posix():en.sha(p) for p in files},manual_registry=en.digest(spec()),development_n=2838,
      budgets=list(BUDGET),fit_count=9945,contexts=51,master_seed=2026102405,authorization='current instruction; Renew development only')
def bind():
    en.bind()
    m=manifest()
    assert m==read(H/'MANIFEST.json') and read(H/'MANUAL_REGISTRY.json')==spec()
    return en.digest(m)
