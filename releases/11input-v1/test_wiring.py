"""Exercise the real module loaders and verify source/definition consistency offline."""
import argparse
import ast
import csv
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BASE = HERE / 'code'
R = BASE / 'Renew'
DEFS = HERE / 'definitions'


def main():
    if not __debug__:
        raise RuntimeError("Run in normal mode without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument('--scratch-dir', type=Path, help='Optional parent of a temporary config-only directory')
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(R/d) for d in ('temporal11','compact_gbst','internal_validation','shap11')]
    sys.path[:0] = [str(R), str(BASE/'src')]
    import compact_revision as compact
    import development_preprocessing as core
    import run_fit, campaign, evaluate_oof, evaluate
    import correction_engine, correction_authority
    import launch_evaluation, transfer, analyze
    import project_b.shared_core_solver_v3 as solver
    from project_b import a5_common
    assert Path(core.__file__).resolve() == R/'development_preprocessing.py'
    for mod in (compact, run_fit, campaign, evaluate_oof, evaluate, correction_engine,
                correction_authority, launch_evaluation, transfer, analyze, solver, a5_common):
        assert Path(mod.__file__).resolve().is_relative_to(BASE), mod.__file__
    assert callable(correction_engine.supervisor_function())
    science = compact.en.science()
    pp, selection, run, metrics = compact.modules()
    assert len(science.context_labels()) == 51
    assert selection.BUDGETS == run.BUDGETS == (6,11,14)
    assert len(metrics.required_keys()) == 180
    assert transfer.STREAMS[-2:] == ('compact11_native','compact14_native')
    assert 'compact11' in str(transfer.required_keys()) and 'compact10' not in str(transfer.required_keys())
    assert launch_evaluation.transfer.csv is csv
    assert len(compact.en.FIVE) == 5 and len(compact.en.allowed_tasks()) == 5 * 16
    assert analyze.IDS == ['subject_id','hadm_id']
    spec = importlib.util.spec_from_file_location('shap_source',analyze.HIST/'analyze_shap.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert callable(module.explain_existing)
    # Only the two public configuration files are needed for the production root-name guard.
    with tempfile.TemporaryDirectory(dir=args.scratch_dir) as scratch:
        proj = Path(scratch)/'Project_B'
        (proj/'config').mkdir(parents=True)
        for file in ('A4_FIELD_DICTIONARY.csv','PREPROCESSING_SPEC.json'):
            shutil.copyfile(BASE/'config'/file, proj/'config'/file)
        frozen = core.load_frozen_preprocessing_spec(proj)
    with (DEFS/'EXTENSION_FIELD_DICTIONARY.csv').open(encoding='utf-8',newline='') as handle:
        assert frozen['field_order'] == [row['column_name'] for row in csv.DictReader(handle)]
    with (DEFS/'CORE_MATRIX_SPEC.csv').open(encoding='utf-8',newline='') as handle:
        assert core.C2_COLUMNS == [row['column_name'] for row in csv.DictReader(handle)]
    with (DEFS/'EXTENSION_REPRESENTATIONS.csv').open(encoding='utf-8',newline='') as handle:
        reps = list(csv.DictReader(handle))
    assert len({row['variable_id'] for row in reps}) == 40
    assert {row['column_name'] for row in reps} == set(frozen['field_order'])
    assert len(frozen['field_order']) == 156
    manual = json.loads((DEFS/'SELECTED_INPUTS.json').read_text())['11']
    grouped = compact.group_columns(manual['effective_selected_groups'],compact.spec())
    candidates = [c for cols in grouped.values() for c in cols]
    active = json.loads((DEFS/'LOCKED_11_DESIGN_ORDER.json').read_text())
    assert len(candidates) == 14 and len(active) == 13
    assert set(candidates) - set(active) == {'initial_gcs_unassessable'}
    mapped = compact.group_columns(manual['effective_selected_groups'],compact.spec(),
                                   {'final_columns': active})
    assert [c for cols in mapped.values() for c in cols] == active
    # Compare the empty SQL template to the exact extractor after upstream token substitution.
    src, = (BASE/'CORRECTED_REPRODUCTION_20261106').rglob('CORE_NEURO_WPR.sql')
    upstream = src.read_text(encoding='utf-8-sig')
    tree = ast.parse((R/'extract.py').read_bytes())
    ns = {'src':upstream,'v':'__COHORT_VALUES__'}
    for node in tree.body:
        if (isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)
                and node.targets[0].id in ('prefix','block','sql')):
            exec(compile(ast.Module(body=[node],type_ignores=[]),'extract.py','exec'),ns)
    assert ns['sql'] == (DEFS/'gcsm_episode_read_only.sql').read_text(encoding='utf-8')
    print('PASS: current study modules, Cox and tree adapters, 51 context labels, 20+156 columns, '
          '11 entries/13 columns, temporal keys, SHAP loader, empty SQL template. No study data or training.')


if __name__ == '__main__':
    main()
