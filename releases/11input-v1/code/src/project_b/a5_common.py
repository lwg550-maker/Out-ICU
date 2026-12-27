"""Task05 synthetic-only contracts shared by the frozen model adapters.

This module deliberately contains no database client and no real-data fit
entry point.  Authority validation hashes frozen artifacts without loading
patient values into a numerical routine.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import platform
import sys
import importlib.metadata
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence


AUTHORITY_HASHES = {
    "FINAL_PROPOSAL.md": "8452F2B78879E44376E09662E110C49C5CE1F7F7CEEF5DE294A6B04D54CAB56C",
    "manifests/A4_FREEZE_MANIFEST.csv": "B78956C978369E4D2F170635552E8C2C3EFF1A6B889B8AC6B83DE00A19162A3A",
    "audit/a4/A4_INDEPENDENT_REVIEW.json": "99398672CFAEB73966AEADE9CB44C4BD3A660E1A6D35B071513C00EC683A4907",
    "data/a4/DEVELOPMENT_INDEX_OUTCOME.csv": "A484225EBBE4138DB9A7961685A8F9D7BFDC138DA9510F2A2EF8D27E03E7D7E0",
    "data/a4/DEVELOPMENT_C2_RAW.csv": "C9D5F347BF241E887C88F1985480B117512648EA5877101482EA9DEB88BCFDCB",
    "data/a4/DEVELOPMENT_EXTENDED_157.csv": "90C1AE01B05804CB628BA0613BA7D9830F2B9742861CB0FC65066544CA49A9EA",
    "data/a4/OUTER_FOLD_ASSIGNMENTS.csv": "1EB0352C8F2CE02F1B63566133A93E3E187594F4BF01A49E8E7FF8A433A8BD02",
    "config/A4_FIELD_DICTIONARY.csv": "845CD8ABE3A986B7E606B5D48102AA28EBA00FD1C19B3527692AF1B5ADD25087",
    "config/RESAMPLING_SPEC.json": "8322663F27C8FC0F419E36B7B99AD851FA95EAD20D44388060DF2DB1BDDADE45",
    "config/FOLD_LOCAL_PREPROCESSING_RULES.json": "A79DA1EC5D6F913C9340350BAFE9E057352DDEE597393E85925E862E4191C0C6",
    "audit/a3/A3_COMPLEXITY_RECEIPT.md": "E1229D130684151AED46E39BDE8229FD691140FF1D88DC5FC63F35F56D5F3AAC",
    "audit/a4/A4_ENVIRONMENT.json": "0B30128164E7066F75ADC4ADB76B921C3A4814B3B42B1612BF5479EFFCFCA6E3",
    "config/TEMPORAL_MATERIALIZATION_SPEC.json": "D28EE1012D9D77CFB92C25E781C9CFE85B0898B03CFD0B6671C02284C71E5E85",
    "docs/sdd/task-05-brief.md": "4496C7D916632DB4BBCAA430A3198D86892B8747A22B4926FC2AE4ED48B8D035",
    "audit/a5/A5_RESEARCHER_DECISIONS.json": "866A5EBC740FC0BD9278A90428AD0962CD4C2ADB1F0ECE5470DE072EBB054BF5",
    "audit/a5/A5_COMPUTE_RESOURCE_AMENDMENT.json": "D01991E673BC46012D7BB6933D90C8D0CB04D538AAF0BC48789CAD7FAB19B979",
}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().upper()


def _project_root(project_root: str | Path) -> Path:
    raw = str(project_root)
    if any(part.lower() == "project_a" for part in Path(raw).parts):
        raise PermissionError("Project_A is outside the Task05 authority boundary")
    root = Path(project_root).resolve()
    if root.name.lower() != "project_b":
        raise PermissionError("Task05 accepts only a Project_B root")
    return root


def validate_researcher_decisions(receipt: Mapping[str, Any]) -> dict[str, Any]:
    events = receipt.get("approval_events")
    if not isinstance(events, list) or len(events) != 3:
        raise ValueError("exactly three ordered approval events are required")
    if receipt.get("authorization_effect") != "NONE" or receipt.get("fit_authorized") is not False:
        raise ValueError("research decisions have no fit-authorization effect")
    expected_ids = ("D1_D4_INITIAL", "D3_SCALE_AMENDMENT", "COMPUTE_RESOURCE_AMENDMENT")
    for event, expected_id in zip(events, expected_ids):
        if event.get("approval_id") != expected_id:
            raise ValueError("approval event order drift")
        if event.get("user_exact_response") != "同意":
            raise ValueError("approval response must be exact")
        if event.get("decision_date_local") != "2026-10-29" or event.get("decision_timezone") != "Asia/Shanghai":
            raise ValueError("approval date or timezone drift")
        if event.get("authorization_effect") != "NONE":
            raise ValueError("approval event cannot authorize fitting")
        for field in ("previous_brief_sha256", "updated_brief_sha256"):
            value = str(event.get(field, ""))
            if len(value) != 64 or value.upper() != value:
                raise ValueError("invalid approval hash")
    if any(left["updated_brief_sha256"] != right["previous_brief_sha256"]
           for left, right in zip(events, events[1:])):
        raise ValueError("approval hash chain is not contiguous")
    if events[-1]["updated_brief_sha256"] != AUTHORITY_HASHES["docs/sdd/task-05-brief.md"]:
        raise ValueError("approval chain does not bind the current brief")
    amendment_path = "audit/a5/A5_COMPUTE_RESOURCE_AMENDMENT.json"
    if events[-1].get("amendment_path") != amendment_path or \
            events[-1].get("amendment_sha256") != AUTHORITY_HASHES[amendment_path]:
        raise ValueError("approval chain does not bind the resource amendment")
    decisions = {row.get("decision_id"): row for row in receipt.get("decisions", [])}
    if set(decisions) != {"D1", "D2", "D3", "D4"} or any(row.get("status") != "APPROVED" for row in decisions.values()):
        raise ValueError("D1-D4 are not fully approved")
    return {"status": "PASS", "approval_event_n": 3, "decision_ids": ["D1", "D2", "D3", "D4"]}


def validate_a5_authorities(project_root: str | Path) -> dict[str, Any]:
    root = _project_root(project_root)
    mismatches: list[str] = []
    for relative, expected in AUTHORITY_HASHES.items():
        path = root / relative
        if not path.is_file() or _sha256(path) != expected:
            mismatches.append(relative)
    if mismatches:
        raise ValueError("A5 authority hash drift: " + ", ".join(mismatches))
    state = json.loads((root / "manifests/PROJECT_STATE.json").read_text(encoding="utf-8"))
    if state.get("phase") != "A5" or state.get("fit_authorized") is not False or state.get("temporal_unsealed") is not False:
        raise PermissionError("unexpected A5 pre-authorization state")
    review = json.loads((root / "audit/a4/A4_INDEPENDENT_REVIEW.json").read_text(encoding="utf-8"))
    if review.get("spec_compliance") != "PASS" or review.get("code_quality") != "APPROVED":
        raise ValueError("A4 independent review is not double PASS")
    decisions = json.loads((root / "audit/a5/A5_RESEARCHER_DECISIONS.json").read_text(encoding="utf-8"))
    validate_researcher_decisions(decisions)
    with (root / "manifests/A4_FREEZE_MANIFEST.csv").open(encoding="utf-8", newline="") as handle:
        manifest_n = sum(1 for _ in csv.DictReader(handle))
    if manifest_n != 63:
        raise ValueError("A4 manifest artifact count drift")
    return {
        "status": "PASS",
        "a4_manifest_artifact_n": manifest_n,
        "frozen_dimensions": [20, 41, 157, 177],
        "fit_authorized": False,
        "temporal_unsealed": False,
        "hash_n": len(AUTHORITY_HASHES),
    }


def guard_a5_input(kind: str, value: Any, *, synthetic_only: bool) -> dict[str, str]:
    rendered = str(value).replace("\\", "/").lower()
    if not synthetic_only:
        raise PermissionError("Task05 implementation audit is synthetic-only")
    if "project_a" in rendered:
        raise PermissionError("Project_A is prohibited")
    if kind == "database_url" or rendered.startswith(("postgresql://", "postgres://")):
        raise PermissionError("database access is prohibited")
    if "data/temporal/" in rendered or "temporal_c2" in rendered:
        raise PermissionError("temporal values are sealed")
    if kind == "fit_input" and "data/a4/development_" in rendered:
        raise PermissionError("real development tables cannot enter a Task05 fit")
    return {"status": "PASS"}


def validate_software_lock(expected: Mapping[str, Any], actual: Mapping[str, Any]) -> dict[str, str]:
    for package in ("lifelines", "scikit-survival"):
        left = expected.get("packages", {}).get(package, {})
        right = actual.get("packages", {}).get(package, {})
        if left.get("version") != right.get("version"):
            raise ValueError(f"{package} version drift")
        for side in (left, right):
            sha = str(side.get("wheel_sha256", ""))
            if len(sha) != 64 or sha.upper() != sha:
                raise ValueError(f"{package} wheel hash missing or invalid")
        if left["wheel_sha256"] != right["wheel_sha256"]:
            raise ValueError(f"{package} wheel hash drift")
    frozen_threads = {"OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
    if expected.get("threads") != frozen_threads or actual.get("threads") != frozen_threads:
        raise ValueError("thread backend drift")
    if int(expected.get("max_fit_workers", -1)) != 12 or int(actual.get("max_fit_workers", -1)) != 12:
        raise ValueError("fit-worker ceiling drift")
    return {"status": "PASS"}


def validate_installed_software_lock(project_root: str | Path) -> dict[str, Any]:
    root = _project_root(project_root)
    lock = json.loads((root / "config/SOFTWARE_LOCK.json").read_text(encoding="utf-8"))
    if platform.python_version() != lock.get("python", {}).get("version"):
        raise ValueError("Python version drift")
    executable = root / lock["python"]["venv_executable"]
    if Path(sys.executable).resolve() != executable.resolve() or _sha256(executable) != lock["python"]["executable_sha256"]:
        raise ValueError("Python executable drift")
    expected_threads = {"OMP_NUM_THREADS": "1", "MKL_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
    if lock.get("threads") != expected_threads or any(os.environ.get(key) != value for key, value in expected_threads.items()):
        raise ValueError("thread environment drift")
    if lock.get("NUMEXPR_NUM_THREADS") != "1" or os.environ.get("NUMEXPR_NUM_THREADS") != "1":
        raise ValueError("NUMEXPR thread drift")
    if lock.get("max_fit_workers") != 12:
        raise ValueError("fit-worker ceiling drift")
    rows = lock.get("offline_wheels", [])
    if len(rows) != lock.get("offline_install", {}).get("wheel_n") or len({row["path"] for row in rows}) != len(rows):
        raise ValueError("offline wheel set is incomplete or duplicated")
    mismatches: list[str] = []
    for row in rows:
        wheel = root / row["path"]
        try:
            installed = importlib.metadata.version(row["distribution"])
        except importlib.metadata.PackageNotFoundError:
            mismatches.append(row["distribution"] + ":missing")
            continue
        if not wheel.is_file() or _sha256(wheel) != row["sha256"] or installed != row["version"] or not row.get("license"):
            mismatches.append(row["distribution"])
    if mismatches:
        raise ValueError("software lock drift: " + ", ".join(mismatches))
    return {"status": "PASS", "wheel_n": len(rows), "hash_mismatch_n": 0,
            "python_version": platform.python_version(), "max_fit_workers": 12}


def authority_guarded_call(project_root: str | Path, callback: Callable[[], Any]) -> Any:
    validate_a5_authorities(project_root)
    return callback()


def make_surv180(index_rows: Iterable[Mapping[str, Any]]) -> tuple[list[float], list[int]]:
    times: list[float] = []
    events: list[int] = []
    for row in index_rows:
        if row.get("admin_180_eligible") not in (1, "1", True):
            raise ValueError("admin_180_eligible must equal 1")
        indicator = row.get("death_180d")
        if indicator not in (0, 1, "0", "1", False, True):
            raise ValueError("death_180d must be binary")
        event = int(indicator)
        raw_time = row.get("death_days_after_t0")
        if event:
            try:
                value = float(raw_time)
            except (TypeError, ValueError) as exc:
                raise ValueError("event time is missing") from exc
            if not math.isfinite(value) or not 0.0 <= value <= 180.0:
                raise ValueError("event time is outside the closed 180-day interval")
            times.append(value)
            events.append(1)
        else:
            if raw_time not in (None, ""):
                value = float(raw_time)
                if not math.isfinite(value) or value <= 180.0:
                    raise ValueError("death indicator and death time are inconsistent")
            times.append(180.0)
            events.append(0)
    return times, events


def validate_surv180_arrays(time: Sequence[float], event: Sequence[int]) -> dict[str, str]:
    """Enforce the same administratively complete 180-day survival object."""
    import numpy as np
    t = np.asarray(time, dtype=float)
    e = np.asarray(event)
    if t.ndim != 1 or e.shape != t.shape or not len(t) or not np.isfinite(t).all() or \
            not set(e.tolist()) <= {0, 1} or np.any(t < 0) or np.any(t > 180) or \
            np.any((e == 0) & (t != 180)):
        raise ValueError("OUTCOME_TRUNCATION_INCONSISTENCY")
    return {"status": "PASS"}


def validate_m0_180d_contract(*, decision: str, training_horizon_days: int, ties: str,
                              baseline: str, core_column_n: int,
                              legacy_fit_authoritative: bool) -> dict[str, str]:
    expected = ("V2_M0_180D_SUPERSEDES_LEGACY_FIT", 180, "efron", "breslow", 20, False)
    actual = (decision, training_horizon_days, ties, baseline, core_column_n, legacy_fit_authoritative)
    if actual != expected:
        raise ValueError("M0 180-day supersession contract drift")
    return {"status": "PASS"}


def validate_shared_survival_inputs(model_inputs: Mapping[str, Mapping[str, Sequence[Any]]]) -> dict[str, str]:
    if set(model_inputs) != {"M0", "M1", "M2"}:
        raise ValueError("M0/M1/M2 survival inputs are required")
    reference = (list(model_inputs["M0"]["time"]), list(model_inputs["M0"]["event"]))
    for name in ("M1", "M2"):
        current = (list(model_inputs[name]["time"]), list(model_inputs[name]["event"]))
        if current != reference:
            raise ValueError("survival arrays differ across model levels")
    return {"status": "PASS"}


def _inner_context(context: Any, master_seed: int) -> tuple[str, int]:
    if context == f"A5|{master_seed}|full_development":
        label = str(context)
        return label, 1
    if not isinstance(context, Mapping):
        raise ValueError("invalid inner-resampling context")
    repeat = int(context["outer_repeat"])
    fold = int(context["outer_fold"])
    return f"A5|{master_seed}|outer_repeat={repeat}|outer_fold={fold}", ((repeat + fold - 2) % 5) + 1


def generate_inner_folds(ids: Sequence[Sequence[int]], events: Sequence[Any], context: Any,
                         spec: Mapping[str, Any]) -> list[int]:
    if len(ids) != len(events) or len(set(map(tuple, ids))) != len(ids):
        raise ValueError("identity/event length mismatch or duplicate identity")
    fold_n = int(spec.get("inner_folds", 5))
    if fold_n != 5:
        raise ValueError("Task05 requires five inner folds")
    master_seed = int(spec.get("master_seed", 2026102405))
    label, start = _inner_context(context, master_seed)
    inner_seed = int(hashlib.sha256(label.encode("utf-8")).hexdigest()[:16], 16)
    seed_hex = f"{inner_seed:016x}"
    assignments: dict[tuple[int, int], int] = {}
    for stratum in (0, 1):
        members: list[tuple[str, int, int]] = []
        for identity, event in zip(ids, events):
            if int(event) != stratum:
                continue
            subject_id, hadm_id = map(int, identity)
            key = f"{seed_hex}|{stratum}|{subject_id}|{hadm_id}"
            members.append((hashlib.sha256(key.encode("utf-8")).hexdigest(), subject_id, hadm_id))
        members.sort()
        for offset, (_, subject_id, hadm_id) in enumerate(members):
            assignments[(subject_id, hadm_id)] = ((start - 1 + offset) % fold_n) + 1
    return [assignments[tuple(map(int, identity))] for identity in ids]


def validate_partition_disjointness(training_ids: Iterable[Sequence[int]],
                                    test_ids: Iterable[Sequence[int]]) -> dict[str, str]:
    if set(map(tuple, training_ids)) & set(map(tuple, test_ids)):
        raise ValueError("training and outer-test identities overlap")
    return {"status": "PASS"}


def derive_model_seed(context: str, model_id: str, candidate_id: str,
                      inner_fold_or_final: str, spec: Mapping[str, Any]) -> int:
    master_seed = int(spec.get("master_seed", 2026102405))
    payload = f"A5MODEL|{master_seed}|{context}|{model_id}|{candidate_id}|{inner_fold_or_final}"
    return int(hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16], 16)


def backend_random_state(seed: int) -> int:
    """Use the low 32 bits of the frozen unsigned 64-bit model seed."""
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed < 2**64:
        raise ValueError("model seed must be an unsigned 64-bit integer")
    return seed % 2**32


def count_formal_fits(algorithm_spec: Mapping[str, Any], inner_spec: Mapping[str, Any]) -> dict[str, int]:
    try:
        fold_n = int(inner_spec["fold_n"])
        outer_n = int(inner_spec["outer_context_n"])
        en = int(algorithm_spec["M2_EN"]["candidate_n"])
        rsf = int(algorithm_spec["RSF"]["candidate_n"])
        gbst = int(algorithm_spec["GBST"]["candidate_n"])
        fixed = int(algorithm_spec["M0"]["candidate_n"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("fit accounting requires frozen algorithm and resampling specs") from exc
    if (fold_n, outer_n, fixed, en, rsf, gbst) != (5, 50, 1, 15, 8, 12) or \
            algorithm_spec["M0"].get("M1_EN_alias") is not True or \
            algorithm_spec["M0"].get("M1_EN_additional_fit_n") != 0:
        raise ValueError("fit accounting configuration drift")
    contexts = outer_n + 1
    per_context = (fixed * fold_n + 1) + (en * fold_n + 1) + 2 * (rsf * fold_n + 1) + 2 * (gbst * fold_n + 1)
    survival = contexts * per_context
    native_models, horizons, regressions = 6, 2, 3
    recalibrators = contexts * native_models * horizons
    streams = native_models * 2
    outer_repeats = outer_n // fold_n
    one_eval = streams * horizons * regressions
    return {"survival_fits": survival, "recalibrators": recalibrators,
            "trainable_objects": survival + recalibrators,
            "development_evaluation_completed": one_eval * outer_repeats * 2001,
            "development_evaluation_attempt_ceiling": one_eval * outer_repeats * 2201,
            "temporal_evaluation_completed": one_eval * 2001,
            "temporal_evaluation_attempt_ceiling": one_eval * 2201}


def candidate_eligibility(family: str, *, eligible_n: int, declared_n: int,
                          complete_candidate: bool) -> str:
    required = {"EN": 12, "RSF": 7, "GBST": 10}
    if family not in required or declared_n != {"EN": 15, "RSF": 8, "GBST": 12}[family]:
        raise ValueError("unknown candidate family or declared grid size")
    return "PASS" if complete_candidate and eligible_n >= required[family] else "ALGORITHM_HOLD"


def validate_fit_receipt(receipt: Mapping[str, Any]) -> dict[str, str]:
    values = {key: int(receipt.get(key, -1)) for key in
              ("planned", "attempted", "succeeded", "failed", "skipped")}
    if any(value < 0 for value in values.values()) or \
            values["planned"] != values["attempted"] + values["skipped"] or \
            values["attempted"] != values["succeeded"] + values["failed"]:
        raise ValueError("fit receipt does not reconcile")
    return {"status": "PASS"}


def classify_failure(code: str) -> str:
    project = {"UPSTREAM_HASH_DRIFT", "PATIENT_FOLD_COLUMN_CHANGE",
               "OUTCOME_TRUNCATION_INCONSISTENCY", "LEAKAGE", "TEMPORAL_ACCESS",
               "CORE_DELETION", "OBJECTIVE_TIES_BASELINE_DRIFT",
               "INVALID_NATIVE_PROBABILITY", "NATIVE_MONOTONICITY_FAILURE",
               "MISSING_PROVENANCE", "SOFTWARE_VERSION_DRIFT",
               "REAL_PATIENT_FIT_BEFORE_AUTHORIZATION", "CORE_DATA_FAILURE",
               "CORE_DEGENERACY", "BINARY_CONTRACT_FAILURE"}
    if code in project or code in {"M0_SELECTED_REFIT_FAILURE", "M2_EN_SELECTED_REFIT_FAILURE"}:
        return "PROJECT_HOLD"
    if code in {"RSF_SELECTED_REFIT_FAILURE", "GBST_SELECTED_REFIT_FAILURE"}:
        return "ALGORITHM_HOLD"
    if code == "RECALIBRATION_FAILURE":
        return "RECALIBRATION_STREAM_HOLD"
    if code == "GLOBAL_BOOTSTRAP_SHORTFALL":
        return "BOOTSTRAP_INTERVALS_HOLD"
    if code in {"DISK_IO_ERROR", "MISSING_PACKAGE", "INTERRUPTION"}:
        return "EXECUTION_ERROR"
    raise ValueError("unknown failure code")

