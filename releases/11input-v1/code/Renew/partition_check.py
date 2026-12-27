from pathlib import Path
import json, sys, shutil
import numpy as np
import pandas as pd
h=Path(__file__).resolve().parent
b=h.parent
sys.path.insert(0,str(b/'src'))
from project_b.a5_common import generate_inner_folds
f=b/'data/cohort_correction_20261105'
ids=['subject_id','hadm_id']
def get(p): return pd.read_csv(p).set_index(ids)
c=get(h/'private/DEVELOPMENT_CORE.csv')
y=get(f/'DEVELOPMENT_INDEX_OUTCOME.csv').loc[c.index]
fold=get(f/'OUTER_FOLD_ASSIGNMENTS.csv').loc[c.index]
rows=[]
def check(label,d):
    rows.append(dict(context=label,n=len(d),unknown=int(d.gcsm_unassessable.sum()),low=int(d.selected_gcsm.between(1,3).sum())))
for r,j in [(r,j) for r in range(1,11) for j in range(1,6)]+[(0,0)]:
    d=c[fold[f'repeat_{r}_fold'].ne(j)] if r else c
    label=f'{r}:{j}' if r else 'full_development'
    ctx={'outer_repeat':r,'outer_fold':j} if r else 'A5|2026102405|full_development'
    check(label,d)
    splits=np.array(generate_inner_folds(list(d.index),y.loc[d.index].death_180d.tolist(),ctx,{'master_seed':2026102405}))
    for k in range(1,6): check(label+f':{k}',d.iloc[np.where(splits!=k)[0]])
r=pd.DataFrame(rows);r.to_csv(h/'PARTITION_COUNTS.csv',index=False)
print('Training partitions:',len(r),'zero unknown:',list(r.loc[r.unknown.eq(0),'context']),'low range:',r.low.min(),r.low.max())
subset=c.selected_gcsm.between(1,3)
print('Development low-score outcomes', y.loc[subset,['death_90d','death_180d']].sum().to_dict())
free=shutil.disk_usage(h).free
report=dict(training_partitions=len(r),zero_unknown_contexts=list(r.loc[r.unknown.eq(0),'context']),
    dev_low_n=int(subset.sum()),dev_low_deaths={k:int(v) for k,v in y.loc[subset,['death_90d','death_180d']].sum().items()},
    disk_free_bytes=free,production_guard_bytes=100*1024**3+128*1024**2,formal_fits_started=False)
(h/'PREFLIGHT.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
