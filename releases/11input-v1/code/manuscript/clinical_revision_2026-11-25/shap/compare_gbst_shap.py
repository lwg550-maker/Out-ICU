"""Read-only supplemental explanation of corrected, locked GBST model objects.

No model, preprocessing, data, temporal analysis, or selection is recomputed.
Produces aggregate clinical and column ranks only, never identifiable rows.
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import importlib.util
import json
import math
import os
from pathlib import Path
import pickle
import sys
import time

import numpy as np


OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[2]
ORIGINAL = ROOT / 'manuscript/final_corrected_2026-11-06'
REPRO = ROOT / 'CORRECTED_REPRODUCTION_20261106'
DATA = ROOT / 'data/cohort_correction_20261105'
N = 2838
MODELS = {
    'M1_GBST': (20, 'e24a5a45fac1f67328f15d14f596784dcc103903ec4b297f539baf2d8fb58983'),
    'M2_GBST': (119, '6e33f30290c9ec48b840c071df41e24dab70f0cc75b56f31f30b18e9bf1d0f47'),
}
COMPACT_SHA = 'e41b9066ec451034f54c230d98a5becf4f7a9ec972d19282388d411881bff30e'
CORE_LABELS = {
    'age':'Age', 'sex':'Sex', 'charlson':'Prior Charlson index', 'rbc':'Red-cell volume',
    'non_rbc':'Non-red-cell transfusion', 'vasopressor_hours':'Vasopressor duration',
    'ventilation_hours':'Invasive ventilation duration', 'icp_procedure':'ICP monitoring or CSF diversion',
    'cranial_operation':'Cranial surgery', 'icu_hours':'ICU episode duration',
    'sofa':'Modified non-neurological SOFA-2', 'terminal_pupil':'Last bilateral pupil assessment',
    'terminal_gcsm':'Last reliable GCS-M', 'wpr':'WBC-to-platelet ratio',
}
EXTENSION_LABELS = {
    'initial_gcs_total':'Early total GCS', 'initial_pupil_nonreactive_count':'Early bilateral pupil assessment',
    'icp_value':'Intracranial pressure', 'hours_since_icp_procedure':'Time since ICP monitoring or CSF diversion',
    'hours_since_cranial_operation':'Time since cranial surgery',
    'invasive_vent_active_t0':'Ventilation active at t0', 'hours_since_invasive_vent_end':'Time since ventilation ended',
    'vasopressor_active_t0':'Vasopressor active at t0', 'hours_since_vasopressor_end':'Time since vasopressor ended',
    'hyperosmolar_ever':'Hyperosmolar therapy', 'rrt_ever':'Kidney replacement therapy',
    'rrt_active_t0':'Kidney replacement therapy active at t0', 'sedative_active_t0':'Sedation active at t0',
    'nmb_active_t0':'Neuromuscular blockade active at t0',
    'heart_rate':'Heart rate', 'systolic_bp':'Systolic blood pressure',
    'mean_arterial_pressure':'Mean arterial pressure', 'respiratory_rate':'Respiratory rate',
    'temperature_c':'Temperature', 'spo2':'Oxygen saturation (SpO2)', 'fio2_fraction':'Inspired oxygen (FiO2)',
    'peep_cmh2o':'Positive end-expiratory pressure', 'hemoglobin':'Hemoglobin',
    'wbc_absolute':'Absolute white-cell count', 'platelet_absolute':'Platelet count',
    'sodium':'Sodium', 'potassium':'Potassium', 'bicarbonate':'Bicarbonate', 'bun':'Blood urea nitrogen',
    'creatinine':'Creatinine', 'glucose':'Glucose', 'lactate':'Lactate',
    'inr':'International normalized ratio', 'albumin':'Albumin', 'bilirubin_total':'Total bilirubin',
    'gcsm_freshness_hours':'GCS-M measurement recency', 'pupil_freshness_hours':'Pupil measurement recency',
    'wpr_freshness_hours':'WPR measurement recency', 'sofa_observed_domain_n':'Observed SOFA-2 domain count',
    'sofa_window_shift':'SOFA-2 window offset', 'sofa_all_domains_unmeasured':'All SOFA-2 domains unmeasured',
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_file(path: Path, expected: str) -> Path:
    if not path.resolve(strict=True).is_relative_to(ROOT.resolve(strict=True)):
        raise ValueError('source escapes Project_B')
    if sha(path) != expected:
        raise ValueError(f'hash mismatch: {path.name}')
    return path


def read_json(path: Path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def check_background(ids, sampled, original):
    want = [(int(x['row_index']), x['subject_id'], x['hadm_id']) for x in original]
    got = [(int(i), *ids[i]) for i in sampled]
    if want != got:
        raise ValueError('original SHAP background identity/order mismatch')


def rank_groups(model, columns, values, groups, compact_membership):
    flattened = [col for _, _, cols in groups.values() for col in cols]
    if len(set(columns)) != len(columns) or sorted(flattened) != sorted(columns):
        raise ValueError('clinical groups must partition the design columns exactly once')
    if values.ndim != 2 or values.shape[1] != len(columns) or not np.isfinite(values).all():
        raise ValueError('invalid SHAP design attribution matrix')
    result, totals = [], np.zeros(values.shape[0], dtype=float)
    for group, (label, source, cols) in groups.items():
        g = values[:, [columns.index(c) for c in cols]].sum(axis=1)
        totals += g
        retained = [col for col in cols if col in compact_membership]
        matched = sorted({compact_membership[col] for col in retained})
        result.append(dict(model=model, rank=0, group_id=group, label=label, source=source,
                           design_columns=';'.join(cols), n=len(g),
                           mean_abs_shap=float(np.abs(g).mean()), mean_signed_shap=float(g.mean()),
                           compact_match='exact' if len(retained) == len(cols) else
                                         'retained_representation' if retained else 'not_retained',
                           compact_group=';'.join(matched),
                           compact_retained_columns=';'.join(retained)))
    if np.max(np.abs(totals-values.sum(axis=1))) >= 1e-12:
        raise ValueError('grouping changed per-patient additive total')
    result.sort(key=lambda row: (-row['mean_abs_shap'], row['group_id']))
    for rank, row in enumerate(result, 1):
        row['rank'] = rank
    return result


def original_shap():
    source = ORIGINAL / 'analyze_shap.py'
    spec = importlib.util.spec_from_file_location('_historical_shap_readonly', source)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    # Preserve lookup ROOT, but redirect all numba/temp outputs to this revision.
    if mod.ROOT != ROOT or mod.N != N or mod.SEED != 20261105:
        raise ValueError('historical SHAP constants mismatch')
    mod.OUT = OUT
    return mod


def saved_c2_transform():
    # Reuse the exact saved-only transform called by the locked evaluator, but
    # import its lone AST node to avoid unrelated module startup or temp writes.
    source = ROOT / 'tools/research_release_20261106/temporal_release.py'
    tree = ast.parse(source.read_text(encoding='utf-8'))
    one = next(x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == 'saved_c2')
    env = {'ast': ast, 'Path': Path}
    exec(compile(ast.Module(body=[one], type_ignores=[]), str(source), 'exec'), env)
    return env['saved_c2'], source


def group_spec(columns, core_definition, ext_definition):
    core = {column: g['id'] for g in core_definition if g['source'] == 'core' for column in g['model_columns']}
    if len(core) != 20 or set(core.values()) != set(CORE_LABELS):
        raise ValueError('expected frozen shared 20-column C2 grouping')
    ext = {row['column_name']: row['variable_id'] for row in ext_definition}
    groups = {}
    for col in columns:
        if col in core:
            group, source = core[col], 'core'
            label = CORE_LABELS[group]
        elif col in ext:
            group, source = ext[col], 'extension'
            label = EXTENSION_LABELS[group]
        else:
            raise ValueError(f'unknown final design column: {col}')
        if group not in groups:
            groups[group] = (label, source, [])
        groups[group][2].append(col)
    for group, (label, source, cols) in list(groups.items()):
        if source == 'extension' and any(c.endswith(('_worst','_highest','_early','_minimum','_maximum')) for c in cols):
            groups[group] = (label + ' summaries', source, cols)
    return groups


def exact_marginal_tree(tree, x, background):
    """Exact marginal Shapley values via the actual tree predictor.

    Only distinct split features are game players. Collapse samples with the
    same outcomes at *every* internal split; all possible hybrids of two such
    equivalence classes reach the same leaf. Keep background multiplicities.
    """
    keep = tree.tree_.feature >= 0
    split_cols = tree.tree_.feature[keep]
    thresholds = tree.tree_.threshold[keep]
    players = list(np.unique(split_cols))
    p = len(players)
    if p > 7:
        raise ValueError('exact-enumeration fallback limited to the bound shallow trees')
    x = np.asarray(x, dtype=np.float32)
    background = np.asarray(background, dtype=np.float32)
    x_codes = x[:,split_cols].astype(np.float64) <= thresholds
    b_codes = background[:,split_cols].astype(np.float64) <= thresholds
    _, ix, inv = np.unique(x_codes, axis=0, return_index=True, return_inverse=True)
    _, ib, counts = np.unique(b_codes, axis=0, return_index=True, return_counts=True)
    foreground = x[ix]
    representative_bg = background[ib]
    weights = counts / len(background)
    values = np.empty((1<<p,len(ix)), dtype=float)
    # The two grouping equivalences are checked against all original
    # individual scores, so neither grouping can silently alter a leaf.
    if not (np.array_equal(tree.predict(foreground)[inv], tree.predict(x))
            and abs(float(tree.predict(representative_bg)@weights)-tree.predict(background).mean()) < 1e-10):
        raise ValueError('exact marginal fallback branch-pattern grouping failed')
    for mask in range(1<<p):
        mixed = np.tile(representative_bg, (len(ix),1))
        for k, player in enumerate(players):
            if mask & (1<<k):
                mixed[:,player] = np.repeat(foreground[:,player],len(ib))
        values[mask] = tree.predict(mixed).reshape(len(ix),len(ib)) @ weights
    phi = np.zeros_like(x, dtype=float)
    for k, player in enumerate(players):
        marginal = np.zeros(len(ix), dtype=float)
        for mask in range(1<<p):
            if not mask & (1<<k):
                marginal += (values[mask | (1<<k)]-values[mask]) / (
                    p * math.comb(p-1,mask.bit_count()))
        phi[:,player] = marginal[inv]
    return phi, float(values[0,0])


def explain_native(historical, model, x, bg):
    # scikit-learn trees cast predict() inputs to float32. Present that same
    # numerical input to both explainer samples and the masker background.
    native = np.asarray(x,dtype=np.float32)
    cast_error = float(np.max(np.abs(model.predict(native)-model.predict(x))))
    if cast_error != 0.:
        raise ValueError('native precision cast changed the locked raw score')
    scratch = OUT/'qa/tmp'
    cache = OUT/'qa/numba_cache'
    for path in (scratch,cache):
        path.mkdir(parents=True,exist_ok=True)
    os.environ['NUMBA_CACHE_DIR'] = str(cache)
    for name in ('TEMP','TMP','TMPDIR'):
        os.environ[name] = str(scratch)
    sys.path.insert(0,str(ROOT/'manuscript/shap_revision_2026-11-05/deps/shap'))
    import shap
    score, tree_sum, constant = historical.ensemble_scores(model,native)
    background = native[bg]
    masker = shap.maskers.Independent(background,max_samples=len(bg))
    if not np.array_equal(masker.data,background):
        raise ValueError('SHAP masker changed the bound background')
    phi = np.zeros_like(native,dtype=float)
    base, tree_max = constant, 0.
    fallback = []
    for number, tree in enumerate(model.estimators_[:,0],1):
        e = shap.TreeExplainer(tree,data=masker,feature_perturbation='interventional',model_output='raw')
        if not np.array_equal(e.data,background):
            raise ValueError('SHAP explainer changed the bound background')
        target = tree.predict(native)
        reason = None
        try:
            v = np.asarray(e.shap_values(native,check_additivity=True,approximate=False))
            e0 = float(np.asarray(e.expected_value).item())
            if v.shape != native.shape or not np.isfinite(v).all():
                raise ValueError('invalid TreeSHAP result')
            error = float(np.max(np.abs(e0+v.sum(axis=1)-target)))
            if error >= 1e-6 or abs(e0-float(target[bg].mean())) >= 1e-10:
                reason = 'native tree additivity or background expectation mismatch'
        except shap.utils._exceptions.ExplainerError as error:
            if 'Additivity check failed' not in str(error):
                raise
            reason = 'TreeExplainer additivity guard failed'
        if reason:
            v, e0 = exact_marginal_tree(tree,native,background)
            fallback.append({'tree_number_one_indexed':number,'reason':reason,'method':'exact marginal coalitions, native tree predictor'})
        error = float(np.max(np.abs(e0+v.sum(axis=1)-target)))
        if not np.isfinite(v).all() or error >= 1e-6 or abs(e0-float(target[bg].mean())) >= 1e-10:
            raise ValueError('strict native-tree additive/expectation verification failure')
        tree_max = max(tree_max,error)
        phi += float(model.learning_rate)*v
        base += float(model.learning_rate)*e0
        if number % 100 == 0:
            print(f'EXPLAINED {number}/{len(model.estimators_)} original trees',flush=True)
    additivity = np.abs(base+phi.sum(axis=1)-score)
    base_error = abs(base-float(score[bg].mean()))
    if not np.isfinite(phi).all() or float(additivity.max()) >= 1e-6 or base_error >= 1e-10:
        raise ValueError('strict native-ensemble additive/expectation verification failure')
    return phi,base,dict(tree_count=len(model.estimators_),learning_rate=float(model.learning_rate),
                         max_tree_additivity_error=tree_max,max_ensemble_additivity_error=float(additivity.max()),
                         expected_vs_background_mean_error=base_error,native_float32_score_difference=cast_error,
                         max_weighted_tree_score_decomposition_error=float(np.max(np.abs(score-tree_sum-constant))),
                         exact_marginal_fallbacks=fallback)


def main():
    began = time.perf_counter()
    output_names = ['SHAP_RANKS.csv','SHAP_DESIGN_COLUMNS.csv','SHAP_COMPARISON_RECEIPT.json']
    if any((OUT/name).exists() for name in output_names):
        raise FileExistsError('do not overwrite an existing SHAP comparison')
    old = read_json(ORIGINAL/'SHAP_ANALYSIS.json')
    if old['status'] != 'complete' or old['n_explained'] != N or old['n_background'] != 200:
        raise ValueError('historical SHAP receipt not complete')
    verify_file(ORIGINAL/'analyze_shap.py', old['analysis_source_sha256'])
    historical = original_shap()
    paths = [DATA/'DEVELOPMENT_C2_RAW.csv', DATA/'DEVELOPMENT_EXTENDED_157.csv']
    for path in paths:
        verify_file(path, old['input_hashes'][path.relative_to(ROOT).as_posix()])
    core_csv, ext_csv = map(historical.read_csv, paths)
    ids = lambda rows: [(r['subject_id'], r['hadm_id']) for r in rows]
    core_ids, ext_ids = ids(core_csv), ids(ext_csv)
    if len(core_ids) != N or len(set(core_ids)) != N or core_ids != ext_ids:
        raise ValueError('corrected development alignment mismatch')
    bg_path = verify_file(ORIGINAL/'private_data/BACKGROUND_ROWS.csv',
                          old['output_hashes']['private_data/BACKGROUND_ROWS.csv'])
    bg = historical.background_indices(N)
    check_background(core_ids, bg, historical.read_csv(bg_path))
    core_rows = [{key: (val if key in ('gender','gcsm_category') else float(val) if val else None)
                  for key,val in row.items() if key not in ('subject_id','hadm_id')} for row in core_csv]
    ext_rows = [{key: float(val) if val else None for key,val in row.items()
                 if key not in ('subject_id','hadm_id')} for row in ext_csv]
    index_path = REPRO/'00_ORGANIZATION/MODEL_ROLE_INDEX.json'
    roles = {r['model']: r for r in read_json(index_path) if r['role']=='package'}
    dep_path = verify_file(ROOT/'src/project_b/development_preprocessing.py',
                           old['input_hashes']['src/project_b/development_preprocessing.py'])
    core_spec_path = ROOT/'config/COMPACT_MANUAL_INPUT_SPEC.json'
    ext_spec_path = ROOT/'config/EXTENDED_REPRESENTATION_SPEC.csv'
    core_spec = read_json(core_spec_path)['groups']
    ext_spec = historical.read_csv(ext_spec_path)
    saved_c2, saved_transform_source = saved_c2_transform()
    sys.path.insert(0, str(ROOT/'src'))
    from project_b.development_preprocessing import transform_preprocessor

    # The candidate is used only to confirm the already frozen set of columns.
    locked = ROOT/'audit/cohort_correction_20261105/release_20261106/TOOL_MODEL_LOCK.json'
    lock = read_json(locked)
    compact_path = verify_file(ROOT/historical.MODEL_REL, COMPACT_SHA)
    if lock['state'] != 'research_only_locked' or lock['files'][historical.MODEL_REL] != COMPACT_SHA:
        raise ValueError('unexpected existing compact version')
    compact = pickle.loads(compact_path.read_bytes())
    c_pp = compact['preprocessor']
    if hashlib.sha256(historical.canonical(c_pp)).hexdigest() != lock['preprocessor_sha256']:
        raise ValueError('compact preprocessor differs from its locked fingerprint')
    c_indices = historical.group_indices(c_pp)
    if len(compact['manual_fields']) != 10 or compact['manual_fields'] != lock['manual_fields']:
        raise ValueError('compact10 schema mismatch')
    c_map = {c_pp['final_columns'][i]: g for g, ii in c_indices.items() for i in ii}
    input_paths = paths+[index_path, dep_path, core_spec_path, ext_spec_path, saved_transform_source,
                        bg_path, compact_path, locked, ORIGINAL/'SHAP_ANALYSIS.json', ORIGINAL/'analyze_shap.py']
    frozen_hashes = {p.relative_to(ROOT).as_posix():sha(p) for p in input_paths}
    clinical, design, diagnostics = [], [], {}
    for name, (width, expected) in MODELS.items():
        role = roles[name]
        if role['sha256'] != expected:
            raise ValueError('frozen final package index mismatch')
        package_path = verify_file(REPRO/role['destination'], expected)
        frozen_hashes[package_path.relative_to(ROOT).as_posix()] = expected
        package = pickle.loads(package_path.read_bytes())
        pp = package['preprocessor']
        backend = package['model']['backend']
        cols = pp['final_columns']
        # GBST is the library/package family ID. The hash-bound role index
        # distinguishes M1_GBST and M2_GBST.
        if (package['model']['model_id'] != 'GBST' or pp['training_n'] != N
                or list(pp['training_indices']) != list(range(N)) or pp['model_family'] != 'GBST'
                or package['model']['training_provenance'] != 'AUTHORIZED_DEVELOPMENT'
                or package['model']['synthetic_only'] or len(cols) != width
                or backend.n_features_in_ != width):
            raise ValueError('saved package scope mismatch: '+name)
        historical.validate_backend(backend)
        core_design = saved_c2(core_rows, package['core_design_parameters'])
        matrix = np.asarray(transform_preprocessor(pp, core_design,
                            None if name == 'M1_GBST' else ext_rows, list(range(N))), dtype=float)
        if matrix.shape != (N,width) or not np.isfinite(matrix).all():
            raise ValueError('saved-transform matrix mismatch')
        groups = group_spec(cols, core_spec, ext_spec)
        print(f'Compute {name}: n={N}; matched background n={len(bg)}; {width} columns; {len(groups)} groups', flush=True)
        values, _, calc = explain_native(historical, backend, matrix, bg)
        rows = rank_groups(name, cols, values, groups, c_map)
        want_exact = {'age','charlson','terminal_gcsm','wpr'}
        if {r['group_id'] for r in rows if r['compact_match'] == 'exact'} != (
           want_exact if name == 'M1_GBST' else want_exact | {'initial_gcs_total'}):
            raise ValueError('exact clinical definition match drift')
        mapped = {col for r in rows for col in r['compact_retained_columns'].split(';') if col}
        if mapped != set(c_map) & set(cols):
            raise ValueError('compact overlap not exhaustive')
        if name == 'M2_GBST' and mapped != set(c_map):
            raise ValueError('compact input not represented in complete extended model')
        clinical.extend(rows)
        lookup = {col:g for g,(_,_,cs) in groups.items() for col in cs}
        design.extend(dict(model=name, column=col, group_id=lookup[col],
                           mean_abs_shap=float(np.abs(values[:,i]).mean()),
                           mean_signed_shap=float(values[:,i].mean()),
                           retained_in_compact10=col in c_map)
                      for i,col in enumerate(cols))
        diagnostics[name] = dict(columns=width, groups=len(groups), input_model_sha256=expected,
                                 exact_groups=sum(x['compact_match']=='exact' for x in rows),
                                 any_retained_groups=sum(x['compact_match']!='not_retained' for x in rows),
                                 **calc)
    for relative, expected in frozen_hashes.items():
        verify_file(ROOT/relative, expected)
    historical.write_csv(OUT/output_names[0], clinical)
    historical.write_csv(OUT/output_names[1], design)
    # Top-10 is a display convention, not a selection rule or a validation test.
    top10 = {name:[r['group_id'] for r in clinical if r['model']==name and r['rank']<=10 and r['compact_match']!='not_retained']
             for name in MODELS}
    receipt = dict(status='complete', completed_utc=datetime.now(timezone.utc).isoformat(),
                   elapsed_seconds=time.perf_counter()-began,
                   role='Post-development descriptive comparison; never used for input selection',
                   n_explained=N,n_background=len(bg), background_seed=historical.SEED,
                   background_ids_and_order_equal_original=True,
                   same_patients_per_model=True, fitted_preprocessors_reused=True,
                   scale='GBST-Cox raw log-relative-hazard score, not mortality probability',
                   explainer='Exact interventional TreeSHAP with native float32 inputs; exact marginal coalition values from the native tree predictor if library additivity disagrees at a split boundary; sum signed within-patient design-column attribution before mean absolute clinical grouping; group aggregation is not coalition SHAP',
                   interpretation='Comparison of each fitted model on the shared sample; magnitude or rank does not establish causal importance, independent increment, or validation of input selection',
                   matched_by='Same locked design column/clinical representation; broader groups marked retained_representation when not all their design columns are retained',
                   top10_display_overlap=top10, per_model=diagnostics,
                   no_refit=True, no_model_or_input_selection=True, no_temporal_records_access=True,
                   no_patient_level_outputs=True,
                   software={name: importlib.metadata.version(name) for name in ('shap','numpy','scikit-learn','scikit-survival')},
                   python=sys.version, input_hashes=frozen_hashes,
                   analysis_source_sha256=sha(Path(__file__)),
                   output_hashes={name:sha(OUT/name) for name in output_names[:-1]})
    historical.write_json(OUT/output_names[-1], receipt)
    print(json.dumps(dict(per_model=diagnostics, top10=top10, elapsed_seconds=receipt['elapsed_seconds']), indent=2))


def verify():
    receipt = read_json(OUT/'SHAP_COMPARISON_RECEIPT.json')
    if receipt['status'] != 'complete' or receipt['analysis_source_sha256'] != sha(Path(__file__)):
        raise ValueError('receipt not bound to completed analysis source')
    for relative, expected in receipt['input_hashes'].items():
        verify_file(ROOT/relative, expected)
    for name, expected in receipt['output_hashes'].items():
        verify_file(OUT/name, expected)
    print(f"PASS: {len(receipt['input_hashes'])} input and {len(receipt['output_hashes'])} aggregate output hashes verified")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--verify', action='store_true')
    args = parser.parse_args()
    verify() if args.verify else main()
