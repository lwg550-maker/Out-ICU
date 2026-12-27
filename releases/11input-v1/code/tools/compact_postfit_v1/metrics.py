"""Frozen numerical evaluation, repeat first and patient paired."""
import numpy as np
from sklearn.metrics import roc_auc_score
from project_b.development_calibration import fit_evaluation_regression_triplet
from project_b.development_bootstrap import _curve_values

STREAMS = ('COMPLETE_M2_GBST', 'COMPACT_6', 'COMPACT_10', 'COMPACT_14')
GRID = (.1, .25, .5, .75, .9)
METRICS = ('brier', 'logloss', 'time_auc', 'calibration_intercept', 'calibration_slope') + tuple(f'calibration_curve_{g:g}' for g in GRID)
CONTRASTS = tuple((c, r) for c, r in ((STREAMS[1], STREAMS[0]), (STREAMS[2], STREAMS[0]), (STREAMS[3], STREAMS[0]), (STREAMS[2], STREAMS[1]), (STREAMS[3], STREAMS[2])))


def required_keys():
    return tuple(sorted([f'stream|{s}|{h}|{m}' for s in STREAMS for h in (90,180) for m in METRICS] + [f'comparison|{c}_minus_{r}|{h}|{m}' for c,r in CONTRASTS for h in (90,180) for m in METRICS]))


def validate_inputs(arrays, outcomes):
    if set(arrays) != set(STREAMS): raise ValueError('EXACT_FOUR_STREAMS_REQUIRED')
    y = {h: np.asarray(outcomes[f'death_{h}d']) for h in (90,180)}
    n = len(y[90])
    if n == 0 or any(v.shape != (n,) or not np.isin(v,[0,1]).all() for v in y.values()) or np.any(y[90]>y[180]): raise ValueError('OUTCOME_SCHEMA')
    a = {s:np.asarray(arrays[s], dtype=float) for s in STREAMS}
    if any(v.shape != (10,n,2) or not np.isfinite(v).all() or np.any((v<0)|(v>1)) or np.any(v[:,:,0]>v[:,:,1]) for v in a.values()): raise ValueError('NATIVE_RISK_SCHEMA')
    return a, y


def _compute(arrays, outcomes, indices, root, details):
    arrays,y = validate_inputs(arrays,outcomes)
    n=len(y[90]); draw=np.asarray(indices)
    if draw.shape!=(n,) or not np.issubdtype(draw.dtype,np.integer) or np.any((draw<0)|(draw>=n)): raise ValueError('PATIENT_DRAW_SCHEMA')
    output={}; states={}; sd={}
    for s in STREAMS:
        for hi,h in enumerate((90,180)):
            sampled=y[h][draw]
            rows=[]
            for repeat in range(10):
                p=arrays[s][repeat,draw,hi]; q=np.clip(p,1e-6,1-1e-6)
                reg=fit_evaluation_regression_triplet(p,sampled,{'project_root':root})
                metrics={'brier':float(np.mean((p-sampled)**2)), 'logloss':float(np.mean(-sampled*np.log(q)-(1-sampled)*np.log1p(-q))), 'time_auc':float(roc_auc_score(sampled,p)), 'calibration_intercept':float(reg['regressions']['intercept'][0]), 'calibration_slope':float(reg['regressions']['slope'][1])}
                metrics.update({f'calibration_curve_{g:g}':float(v) for g,v in zip(GRID,_curve_values(reg))})
                rows.append({'repeat':repeat+1,'metrics':metrics,'regression':reg,'support_min':float(p.min()),'support_max':float(p.max())})
            for m in METRICS:
                values=[r['metrics'][m] for r in rows]; key=f'stream|{s}|{h}|{m}'
                output[key]=float(np.mean(values)); sd[key]=float(np.std(values,ddof=1))
            if details: states[f'{s}|{h}']=rows
    for c,r in CONTRASTS:
        for h in (90,180):
            for m in METRICS:
                key=f'comparison|{c}_minus_{r}|{h}|{m}'
                output[key]=output[f'stream|{c}|{h}|{m}']-output[f'stream|{r}|{h}|{m}']
                if details:
                    deltas=[a['metrics'][m]-b['metrics'][m] for a,b in zip(states[f'{c}|{h}'],states[f'{r}|{h}'])]
                    sd[key]=float(np.std(deltas,ddof=1))
    if set(output)!=set(required_keys()) or not np.isfinite(list(output.values())).all(): raise ValueError('NONFINITE_REQUIRED_OUTPUT')
    return {'outputs':output,'by_repeat':states,'repeat_sd_descriptive':sd}


def compute_outputs(arrays,outcomes,indices,root):
    return _compute(arrays,outcomes,indices,root,False)['outputs']


def point_estimates(arrays,outcomes,root):
    return _compute(arrays,outcomes,list(range(len(outcomes['death_90d']))),root,True)
