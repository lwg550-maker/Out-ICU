"""Corrected candidate10: exact raw-score SHAP; never fit or select a model.

Run only after T1 and T2 completion, explicitly confirmed by the coordinating
research task. Dependencies under the historical revision are read-only.
"""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import csv
import hashlib
import importlib.metadata
import json
import os
import pickle
import sys
import time
import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
RELEASE = ROOT/'audit/cohort_correction_20261105/release_20261106'
MODEL_REL = 'audit/cohort_correction_20261105/candidate10_review/candidate10.pickle'
MODEL_SHA = 'e41b9066ec451034f54c230d98a5becf4f7a9ec972d19282388d411881bff30e'
SEED = 20261105
N = 2838
LABELS = {'age': 'Age (years)', 'charlson': 'Prior Charlson (points)',
          'terminal_gcsm': 'Last reliable GCS-M (category)',
          'wpr': 'WPR (ratio) + unavailable', 'initial_gcs': 'Initial GCS total (points)',
          'spo2_last': 'Last SpO2 (%)', 'hemoglobin_last': 'Last hemoglobin (g/dL)',
          'wbc_absolute_last': 'Last WBC (10^9/L)', 'bun_last': 'Last BUN (mg/dL)'}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verified_bytes(path, expected):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('hash drift: '+str(path))
    return data


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def group_indices(pp):
    columns = pp['final_columns']; groups = pp['selected_group_ids']
    if len(columns) != 13 or len(set(columns)) != 13 or len(groups) != 9 or set(groups) != set(LABELS):
        raise ValueError('corrected nine groups / thirteen columns required')
    indices = {g: [columns.index(c) for c in pp['group_columns'][g]] for g in groups}
    if any(not ix for ix in indices.values()) or sorted(sum(indices.values(), [])) != list(range(13)):
        raise ValueError('group columns must cover every design column exactly once')
    return indices


def aggregate_groups(phi, indices):
    return np.column_stack([phi[:, ix].sum(axis=1) for ix in indices.values()])


def validate_rows(tables):
    keys = [[(r['subject_id'], r['hadm_id']) for r in rows] for rows in tables]
    if len(keys) != 3 or any(len(k) != N or len(set(k)) != N for k in keys) or not keys[0] == keys[1] == keys[2]:
        raise ValueError('development N=2838, unique IDs and identical row order required')


def validate_backend(model):
    if (type(model).__name__ != 'GradientBoostingSurvivalAnalysis'
            or type(model).__module__ != 'sksurv.ensemble.boosting'
            or getattr(model, 'loss', None) != 'coxph'
            or getattr(model, 'dropout_rate', None) != 0
            or hasattr(model, '_scale')):
        raise ValueError('original GBST-Cox without dropout required')
    trees = model.estimators_
    if trees.ndim != 2 or trees.shape[1] != 1 or trees.shape[0] < 1 or not np.isfinite(model.learning_rate) or model.learning_rate <= 0:
        raise ValueError('invalid saved ensemble')


def background_indices(n):
    return np.sort(np.random.default_rng(SEED).choice(n, size=200, replace=False))


def ensemble_scores(model, x):
    score = np.asarray(model.predict(x), dtype=float)
    tree_sum = np.zeros(len(x), dtype=float)
    for tree in model.estimators_[:, 0]:
        tree_sum += float(model.learning_rate)*tree.predict(x)
    residual = score-tree_sum
    constant = float(residual[0])
    if not np.isfinite(score).all() or np.max(np.abs(residual-constant)) > 1e-10:
        raise ValueError('original scores differ from weighted trees by nonconstant initialization')
    return score, tree_sum, constant


def explain_existing(model, x, background_idx):
    # No package install, no mutation of historical dependency/cache directories.
    os.environ['NUMBA_CACHE_DIR'] = str(OUT/'qa/numba_cache')
    os.environ['TMPDIR'] = str(OUT/'qa/tmp')
    os.environ['TEMP'] = os.environ['TMPDIR']; os.environ['TMP'] = os.environ['TMPDIR']
    (OUT/'qa/tmp').mkdir(parents=True, exist_ok=True)
    (OUT/'qa/numba_cache').mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT/'manuscript/shap_revision_2026-11-05/deps/shap'))
    import shap
    score, tree_sum, constant = ensemble_scores(model, x)
    background = x[background_idx]
    masker = shap.maskers.Independent(background, max_samples=len(background_idx))
    if not np.array_equal(masker.data, background):
        raise ValueError('background unexpectedly changed')
    phi = np.zeros_like(x, dtype=float); base = constant; max_tree_error = 0.
    for number, tree in enumerate(model.estimators_[:, 0], 1):
        explainer = shap.TreeExplainer(tree, data=masker, feature_perturbation='interventional', model_output='raw')
        if not np.array_equal(explainer.data, background): raise ValueError('explainer background drift')
        values = np.asarray(explainer.shap_values(x, check_additivity=True, approximate=False))
        expected = float(np.asarray(explainer.expected_value).item())
        max_tree_error = max(max_tree_error, float(np.max(np.abs(expected+values.sum(axis=1)-tree.predict(x)))))
        phi += float(model.learning_rate)*values
        base += float(model.learning_rate)*expected
        if number % 100 == 0:
            print(f'EXPLAINED {number}/{len(model.estimators_)} original trees', flush=True)
    error = np.abs(base+phi.sum(axis=1)-score)
    base_error = abs(base-float(score[background_idx].mean()))
    if not np.isfinite(phi).all() or np.max(error) >= 1e-6 or base_error >= 1e-10:
        raise ValueError('SHAP additivity/background expectation guard failed')
    return phi, base, dict(tree_count=len(model.estimators_), learning_rate=float(model.learning_rate),
        constant_initialization=constant, max_raw_score_vs_weighted_trees_plus_constant_error=float(np.max(np.abs(score-tree_sum-constant))),
        max_raw_score_vs_tree_sum_error=float(np.max(np.abs(score-tree_sum))),
        max_tree_additivity_error=max_tree_error, max_ensemble_additivity_error=float(np.max(error)),
        mean_ensemble_additivity_error=float(np.mean(error)), background_mean_score=float(score[background_idx].mean()),
        expected_vs_background_mean_error=base_error)


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def write_csv(path, rows):
    rows = list(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)


def load_locked():
    lock_path = RELEASE/'TOOL_MODEL_LOCK.json'
    lock = json.loads(lock_path.read_text(encoding='utf-8'))
    if lock.get('state') != 'research_only_locked' or lock.get('clinical_validated') is not False or lock.get('roles') != {'primary': 10, 'backup': 14}:
        raise ValueError('actual research-only model lock required')
    if lock['files'].get(MODEL_REL) != MODEL_SHA: raise ValueError('wrong corrected candidate hash')
    data = {}
    for relative, expected in lock['files'].items():
        target = (ROOT/relative).resolve()
        if not target.is_relative_to(ROOT.resolve()): raise ValueError('lock path outside Project_B')
        data[relative] = verified_bytes(target, expected)
    sys.path.insert(0, str(ROOT/'src'))
    package = pickle.loads(data[MODEL_REL])
    pp = package['preprocessor']
    if hashlib.sha256(canonical(pp)).hexdigest() != lock['preprocessor_sha256']:
        raise ValueError('saved preprocessor differs from research lock')
    if package['manual_fields'] != lock['manual_fields'] or len(package['manual_fields']) != 10 or pp['training_n'] != N:
        raise ValueError('manual schema or training cohort mismatch')
    group_indices(pp); validate_backend(package['model']['backend'])
    return package, lock, sha(lock_path)


def main(prerequisites_complete=False):
    if not prerequisites_complete:
        raise ValueError('coordinator must confirm T1 calculator and T2 temporal completion before actual SHAP')
    began = time.time()
    existing = OUT/'SHAP_ANALYSIS.json'
    if existing.exists():
        report = json.loads(existing.read_text(encoding='utf-8'))
        if report.get('status') != 'complete': raise ValueError('existing incomplete analysis; inspect before resume')
        for relative, expected in report['output_hashes'].items(): verified_bytes(OUT/relative, expected)
        for relative, expected in report['input_hashes'].items(): verified_bytes(ROOT/relative, expected)
        if report['analysis_source_sha256'] != sha(Path(__file__)): raise ValueError('source changed after completed analysis')
        print('Completed output verified and preserved; no SHAP rerun.', flush=True)
        return
    if any((OUT/'private_data').glob('*')) or any((OUT/'source_data').glob('*')):
        raise ValueError('partial output exists; preserve and inspect before restarting')
    package, lock, lock_sha = load_locked()
    pp = package['preprocessor']; model = package['model']['backend']; cols = pp['final_columns']
    paths = [ROOT/'data/cohort_correction_20261105'/name for name in (
        'DEVELOPMENT_C2_RAW.csv', 'DEVELOPMENT_EXTENDED_157.csv', 'DEVELOPMENT_INDEX_OUTCOME.csv')]
    hashes = {str(p.relative_to(ROOT)).replace('\\', '/'): sha(p) for p in paths}
    hashes.update(lock['files']); hashes[str((RELEASE/'TOOL_MODEL_LOCK.json').relative_to(ROOT)).replace('\\', '/')] = lock_sha
    a, b, outcomes = [read_csv(p) for p in paths]
    validate_rows([a, b, outcomes])
    # Outcome-index table is used only for ID-order verification, never selection.
    needed = {column for group in pp['groups'] for column in group['raw_columns']}
    records = []
    for left, right in zip(a, b):
        merged = {**left, **right}
        records.append({k: merged[k] if k == 'gcsm_category' else
                        (None if merged[k] in ('', 'NA', 'NaN', 'nan') else float(merged[k])) for k in needed})
    from project_b.compact_preprocessing import transform_preprocessor
    x = transform_preprocessor(pp, records)
    if x.shape != (N, 13) or not np.isfinite(x).all(): raise ValueError('invalid saved preprocessing result')
    background_idx = background_indices(N)
    phi, base, diagnostics = explain_existing(model, x, background_idx)
    indices = group_indices(pp); groups = list(indices); grouped = aggregate_groups(phi, indices)
    group_error = float(np.max(np.abs(grouped.sum(axis=1)-phi.sum(axis=1))))
    if group_error > 1e-12: raise ValueError('signed group sum changed total attribution')
    summary = [dict(group=g, label=LABELS[g], design_columns=';'.join(cols[c] for c in indices[g]),
                    n=N, mean_abs_shap=float(np.abs(grouped[:,j]).mean()),
                    mean_signed_shap=float(grouped[:,j].mean()), median_shap=float(np.median(grouped[:,j])),
                    q025=float(np.quantile(grouped[:,j], .025)), q975=float(np.quantile(grouped[:,j], .975)))
               for j,g in enumerate(groups)]
    summary.sort(key=lambda r: -r['mean_abs_shap'])
    for rank, record in enumerate(summary, 1): record['rank'] = rank
    write_csv(OUT/'source_data/SHAP_GROUP_SUMMARY.csv', summary)
    write_csv(OUT/'source_data/SHAP_COLUMN_SUMMARY.csv',
        [dict(column=c, group=next(g for g,ix in indices.items() if j in ix),
              mean_abs_shap=float(np.abs(phi[:,j]).mean()), mean_signed_shap=float(phi[:,j].mean())) for j,c in enumerate(cols)])
    write_csv(OUT/'private_data/SHAP_GROUP_LONG.csv',
        (dict(row_index=i, group=g, shap=float(grouped[i,j])) for j,g in enumerate(groups) for i in range(N)))
    write_csv(OUT/'private_data/SHAP_DEPENDENCE.csv',
        (dict(row_index=i, age=r['age_at_admit'], age_shap=float(grouped[i,groups.index('age')]),
              gcsm_category=r['gcsm_category'], gcsm_shap=float(grouped[i,groups.index('terminal_gcsm')]),
              wpr_ratio=None if r['log2_wpr'] is None else 2**r['log2_wpr'],
              wpr_unavailable=r['wpr_unavailable'], wpr_shap=float(grouped[i,groups.index('wpr')])) for i,r in enumerate(records)))
    write_csv(OUT/'private_data/BACKGROUND_ROWS.csv',
        (dict(row_index=int(i), subject_id=a[i]['subject_id'], hadm_id=a[i]['hadm_id']) for i in background_idx))
    np.savez_compressed(OUT/'private_data/SHAP_ALL_COLUMNS.npz', subject_id=np.array([r['subject_id'] for r in a]),
        hadm_id=np.array([r['hadm_id'] for r in a]), design=x, columns=np.array(cols), shap=phi,
        groups=np.array(groups), group_shap=grouped, raw_score=model.predict(x),
        expected_value=np.array(base), background_indices=background_idx)
    from scipy.stats import spearmanr
    paired = [(2**r['log2_wpr'], r['wbc_absolute_last']) for r in records
              if r['log2_wpr'] is not None and r['wbc_absolute_last'] is not None]
    rho = float(spearmanr(np.array(paired)[:,0], np.array(paired)[:,1]).statistic)
    outputs = {str(p.relative_to(OUT)).replace('\\','/'): sha(p)
               for directory in ('source_data','private_data') for p in sorted((OUT/directory).glob('*')) if p.is_file()}
    report = dict(status='complete', completed_utc=datetime.now(timezone.utc).isoformat(),
        analysis_role='Post-development exploratory descriptive model explanation; noncausal',
        chronology='Original SHAP introduced 2026-11-05 after development; corrected rerun 2026-11-06 after cohort correction and T1/T2 work; not backdated',
        original_introduction_date='2026-11-05', corrected_analysis_date='2026-11-06',
        model_sha256=MODEL_SHA, research_lock_sha256=lock_sha, n_explained=N, n_background=200,
        background_seed=SEED, background_selection='Uniform random without replacement; sorted original indices; no outcome filter',
        scale='GBST-Cox raw f(x), log-relative-hazard-score; not 90/180-day mortality probability',
        horizons='One raw-score explanation shared by 90 and 180 days, not horizon-specific probability attribution',
        explainer='Exact interventional TreeSHAP for each saved original tree, weighted by saved learning rate; no surrogate',
        dependence='Marginal background integration breaks dependence between present/absent columns; not conditional/causal SHAP',
        grouping='Signed within-patient sum first, then mean absolute group contribution; presentation sums, not nine-player coalition SHAP',
        wpr_caution='WPR and absolute WBC are correlated inputs; WPR paired CBC and separate last WBC need not be the same measurement',
        wpr_vs_separate_last_wbc=dict(n=len(paired), spearman_rho=rho if np.isfinite(rho) else None, role='descriptive input dependence only'),
        predetermined_dependence_plots=['age','terminal_gcsm','wpr'], no_smoothing_or_threshold_search=True,
        groups=indices, labels=LABELS, columns=cols, expected_value=base,
        max_group_sum_error=group_error, **diagnostics,
        no_refit=True, no_hyperparameter_selection=True, no_outcome_or_input_definition_change=True,
        no_temporal_shap=True, no_temporal_evaluation=True, no_database_access=True,
        source_hashes={k:v for k,v in hashes.items() if k.startswith('data/')}, input_hashes=hashes,
        analysis_source_sha256=sha(Path(__file__)), output_hashes=outputs,
        software={name: importlib.metadata.version(name) for name in ('shap','numba','llvmlite','slicer','tqdm','numpy','pandas','scikit-learn','scikit-survival','scipy')},
        python=sys.version, elapsed_seconds=time.time()-began)
    for relative, expected in hashes.items(): verified_bytes(ROOT/relative, expected)
    write_json(existing, report)
    print(json.dumps(dict(n=N, background_n=200, **diagnostics, elapsed_seconds=report['elapsed_seconds']), indent=2), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prerequisites-complete', action='store_true', help='coordinator confirms calculator and temporal evaluation completed')
    args = parser.parse_args()
    main(args.prerequisites_complete)
