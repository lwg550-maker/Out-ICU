from pathlib import Path
import json
import numpy as np
import pandas as pd
h=Path(__file__).resolve().parent
b=h.parent
p=h/'private'
dev=b/'data/cohort_correction_20261105'
ids=['subject_id','hadm_id']
def get(path):
    return pd.read_csv(path).set_index(ids,verify_integrity=True)
m=get(dev/'FORMAL_PREFIT_MASTER_N3244.csv')
g=get(p/'gcsm_extract.csv')
assert len(g)==len(m)==3244 and m.index.isin(g.index).all()
g=g.reindex(m.index)
M=lambda s: pd.to_datetime(s,format='mixed')
v=g.selected_gcsm.notna()
event=M(g.gcsm_event_time); available=M(g.gcsm_availability_time)
t0=M(m.t0); start=M(m.episode_start); u=g.gcsm_unassessable
assert set(u.unique())<={0,1} and v.equals(u.eq(0))
assert v.equals(event.notna()) and v.equals(available.notna()) and v.equals(g.gcsm_assessment_age_hours.notna())
assert g.selected_gcsm[v].isin(range(1,7)).all() and (event[v]>=start[v]).all() and (event[v]<t0[v]).all()
assert (available[v]>=event[v]).all() and (available[v]<=t0[v]).all()
assert np.allclose((t0[v]-event[v]).dt.total_seconds()/3600,g.gcsm_assessment_age_hours[v],rtol=0,atol=1e-9)
old=m.selected_gcsm.notna()
ok=old & (M(m.gcsm_event_time)>=start)
assert g.selected_gcsm[ok].eq(m.selected_gcsm[ok]).all() and event[ok].eq(M(m.gcsm_event_time)[ok]).all() and available[ok].eq(M(m.gcsm_availability_time)[ok]).all()
assert (g.gcsm_assessment_age_hours[(~old)&v]>6).all()
master=m.drop(columns=list(set(m)&set(g))+['gcsm_category','gcsm_4_5','gcsm_1_3']).join(g)
master.to_csv(p/'master.csv')
report={'paired_previous_eligible_records_verified':int(ok.sum()),'old_pre_episode':int((old&~ok).sum()),'eras':{}}
used=set()
for era,n,src in [('DEVELOPMENT',2838,dev),('TEMPORAL',406,b/'data/temporal')]:
    core=get(src/(era+'_C2_RAW.csv'))
    ext=get(src/(era+'_EXTENDED_157.csv'))
    idx=core.index
    assert len(idx)==n and idx.isin(m.index).all() and idx.isin(ext.index).all() and len(ext)==n and not used.intersection(idx)
    used.update(idx)
    new=g.loc[idx]
    core.drop(columns=['gcsm_category']).join(new[['selected_gcsm','gcsm_unassessable','gcsm_assessment_age_hours']]).to_csv(p/(era+'_CORE.csv'))
    assert len(ext.columns)==157 and 'gcsm_freshness_hours' in ext
    ext.drop(columns=['gcsm_freshness_hours']).to_csv(p/(era+'_EXT156.csv'))
    a=m.loc[idx]; s=new.selected_gcsm
    rescued=a.selected_gcsm.isna()&s.notna()
    report['eras'][era]=dict(n=n,old_missing=int(a.selected_gcsm.isna().sum()),new_missing=int(s.isna().sum()),rescued=int(rescued.sum()),
      old_low=int(a.selected_gcsm.between(1,3).sum()),new_low=int(s.between(1,3).sum()),
      observed_by_score={str(k):int(s.eq(k).sum()) for k in range(1,7)},
      age_hours_quantile_0_25_50_75_100=list(new.gcsm_assessment_age_hours.dropna().quantile([0,.25,.5,.75,1]).round(3)),
      rescued_age_median_hours=round(float(new.loc[rescued,'gcsm_assessment_age_hours'].median()),3))
assert len(used)==3244
(h/'EXTRACTION_QA.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
