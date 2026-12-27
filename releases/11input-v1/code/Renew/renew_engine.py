"""Production wiring for the approved Renew inputs. No patient fitting at import."""
from pathlib import Path
import hashlib,json,os,sys,types
import numpy as np
import pandas as pd
H=Path(__file__).resolve().parent; B=H.parent; RUN=H/'main_fit'
SRC=B/'src/project_b'; DATA=B/'data/cohort_correction_20261105'
sys.path.insert(0,str(B/'src'))
from project_b.en_checked_v4 import fit_numeric_once,validate_persisted_numeric
from project_b.m0_recovery_execute import durable_json
from project_b.a5_common import generate_inner_folds,make_surv180
from development_preprocessing import C2_COLUMNS
assert C2_COLUMNS.index('gcsm_unassessable')==17
FIVE={'2:3:2','5:3:2','7:2:2','8:1:2','9:4:4'}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def manifest():
    files=[H/n for n in ('run_fit.py','renew_engine.py','development_preprocessing.py','PARTITION_COUNTS.csv','private/DEVELOPMENT_CORE.csv','private/DEVELOPMENT_EXT156.csv')]
    files += [DATA/n for n in ('OUTER_FOLD_ASSIGNMENTS.csv','DEVELOPMENT_INDEX_OUTCOME.csv')]
    files += sorted(SRC.glob('*.py')) + [B/'config'/n for n in ('A4_FIELD_DICTIONARY.csv','PREPROCESSING_SPEC.json')]
    return {'scope':'development fits only; all 51 contexts; no old fits or later-era inputs','zero_only':sorted(FIVE),
            'files':{p.relative_to(B).as_posix():sha(p) for p in files},'authorization':'current user, Renew only'}
ACTIVE=None
def authorize(root):
    if Path(root).resolve()!=B or ACTIVE is None:raise PermissionError('Renew development binding required')
def bind():
    global ACTIVE
    m=json.loads((RUN/'MANIFEST.json').read_text())
    if manifest()!=m:raise ValueError('RENEW_BINDING_DRIFT')
    ACTIVE=digest(m)
def label(context,fold):
    if context=='full_development':return f'full_development:{fold}'
    return ':'.join([p.split('=')[1] for p in context.split('|')]+[str(fold)])
def table(path):
    df=pd.read_csv(path).set_index(['subject_id','hadm_id'])
    assert df.index.is_unique
    return df
def context_data():
    y=table(DATA/'DEVELOPMENT_INDEX_OUTCOME.csv'); ix=y.index
    fold=table(DATA/'OUTER_FOLD_ASSIGNMENTS.csv')
    core=table(H/'private/DEVELOPMENT_CORE.csv');ext=table(H/'private/DEVELOPMENT_EXT156.csv')
    assert all(len(df)==len(ix)==2838 and ix.isin(df.index).all() for df in (core,ext,fold))
    def records(df):return df.astype(object).where(df.notna(),None).to_dict('records')
    core,ext=records(core.loc[ix]),records(ext.loc[ix])
    t,e=make_surv180(records(y));d=y.death_90d.tolist()
    assert (sum(e),sum(d))==(435,359)
    for r,j in [(r,j) for r in range(1,11) for j in range(1,6)]+[(0,0)]:
        mask=(fold.loc[ix,f'repeat_{r}_fold'].to_numpy()==j) if r else np.zeros(len(ix),bool)
        a=np.flatnonzero(~mask);b=np.flatnonzero(mask)
        name=f'outer_repeat={r}|outer_fold={j}' if r else 'full_development'
        yield dict(context=name,ids=ix[a].tolist(),target_ids=ix[b].tolist(),core_training=[core[i] for i in a],
          core_target=[core[i] for i in b],extension_training=[ext[i] for i in a],extension_target=[ext[i] for i in b],
          times=[t[i] for i in a],events=[e[i] for i in a],outcome90=[d[i] for i in a])
def allowed_tasks():
    out=set()
    for val in FIVE:
        r,j,k=val.split(':');c=f'outer_repeat={r}|outer_fold={j}'
        for m,n in [('M0',['fixed']),('M2_EN',map(str,range(15)))]:
            for a in n:out.add(hashlib.sha256(f'{c}|{m}|{a}|inner={k}'.encode()).hexdigest())
    return out
class FixedZero:
    def __init__(self,fit,keep):
        self.fit=fit;self.keep=keep;self.names=[f'x{i:03d}' for i in range(len(keep))]
        v=np.zeros(len(keep));v[keep]=fit.params_.to_numpy()
        self.params_=pd.Series(v,index=self.names)
        self.baseline_cumulative_hazard_=fit.baseline_cumulative_hazard_
    def predict_partial_hazard(self,df):
        a=np.asarray(df)[:,self.keep]
        return self.fit.predict_partial_hazard(pd.DataFrame(a,columns=self.fit.params_.index))
def solve(x,t,e,spec,alpha=0.,lam=0.,anchor=None,model_id='M0'):
    authorize(spec['project_root'])
    ledger=Path(spec['ledger_directory']).resolve();out=Path(spec['numerical_evidence_directory']).resolve()
    assert ledger.parent==RUN/'contexts' and out.parent==ledger/'numerical_evidence'
    x=np.asarray(x);keep=np.ones(x.shape[1],bool)
    fixed=out.name in allowed_tasks()
    if fixed:
        assert np.all(x[:,17]==0)
        keep[17]=False
    assert np.allclose(x[:,keep].std(0),1,atol=1e-10)
    anchor=None if anchor is None else np.r_[anchor,np.zeros(x.shape[1]-20)][keep]
    fit,proof=fit_numeric_once(x[:,keep],t,e,out,alpha=alpha,scientific_lambda=lam,core_n=20-int(fixed),reference_beta=anchor)
    backend=FixedZero(fit,keep) if fixed else fit
    if fixed:
        assert backend.params_.iloc[17]==0.
    return dict(model_id=model_id,backend=backend,columns=list(backend.params_.index),numerical_acceptance=proof['acceptance'],
        acceptance_diagnostics=proof['acceptance'],core_ridge_lambda=proof['core_ridge_lambda'],synthetic_only=False,
        numerical_evidence={'path':(out/'NUMERICAL_EVIDENCE.json').relative_to(ledger).as_posix(),'sha256':sha(out/'NUMERICAL_EVIDENCE.json')})
def fit_m0(x,t,e,spec):return solve(x,t,e,spec)
def fit_m2_en(x,t,e,factors,candidate,spec):
    assert list(factors)==[0]*20+[1]*(len(x[0])-20)
    return solve(x,t,e,spec,candidate['alpha'],candidate['lambda'],spec['m0_core_beta'],'M2_EN')
def science():
    for name in ('development_gbst','development_rsf','serialization_context_v6'):
        key='renew_'+name
        if key in sys.modules:continue
        source=(SRC/(name+'.py')).read_text(encoding='utf8')
        source=source.replace('from .','from project_b.')
        source=source.replace('from project_b.development_authorization import validate_development_authorization',
                              'from renew_engine import authorize as validate_development_authorization')
        if name=='serialization_context_v6':
            for mod,new in [('development_preprocessing','development_preprocessing'),('serialization_checked_v6','renew_engine'),('development_rsf','renew_development_rsf'),('development_gbst','renew_development_gbst')]:
                source=source.replace('from project_b.'+mod+' import','from '+new+' import')
            token="'partition_role':'inner_training','model_level'"
            assert source.count(token)==3
            source=source.replace(token,"'renew_partition':renew_label(context,fold),'partition_role':'inner_training','model_level'")
        mod=types.ModuleType(key);mod.__file__=str(SRC/(name+'.py'));mod.renew_label=label;sys.modules[key]=mod
        exec(compile(source,mod.__file__,'exec'),mod.__dict__)
    return sys.modules['renew_serialization_context_v6']
