"""Offline checks for the 11-input release. Run: python -B test_scientific_rules.py

All examples are artificial. No clinical data, model objects, database, fitting,
bootstrap draws, or production entry points are used. SQL checks are textual.
"""
import csv
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parent
DEFS = ROOT / "definitions"
RENEW = ROOT / "code" / "Renew"
sys.dont_write_bytecode = True
sys.path[:0] = [str(RENEW / "compact_gbst"), str(RENEW), str(ROOT / "code" / "src")]

import compact_revision as revision
import development_preprocessing as core
import numpy as np


def definition(name):
    return json.loads((DEFS / name).read_text(encoding="utf-8"))


def sample(score, hours, unavailable=0):
    return dict(age_at_admit=50, gender="F", charlson_prior_no_age=1,
                rbc_completed_ml=0, non_rbc_component_ever=0,
                vasopressor_active_hours=0, cumulative_invasive_ventilation_hours=0,
                icp_monitor_or_csf_diversion_ever=0, cranial_operation_ever=0,
                icu_episode_hours=72, modified_non_neuro_sofa2_total=1,
                abnormal_non_neuro_organ_count=1, nonreactive_pupil_count=0,
                pupil_unassessable=0, selected_gcsm=score,
                gcsm_assessment_age_hours=hours, gcsm_unassessable=unavailable,
                wpr=0.125, wpr_unavailable=0)


class ScientificRules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Import the actual 11-input adapters, not the legacy base functions.
        cls.pp, cls.selection, cls.runner, cls.metrics = revision.modules()
        cls.spec = revision.spec()
        cls.selected = definition("SELECTED_INPUTS.json")
        cls.motor = revision.ordered_groups(["terminal_gcsm"], cls.spec)[0]
        cls.names = ["selected_gcsm", "gcsm_assessment_age_hours", "gcsm_unassessable"]

    def test_episode_query_contract(self):
        sql = " ".join((DEFS / "gcsm_episode_read_only.sql").read_text(
            encoding="utf-8").lower().split())
        for phrase in ("begin transaction read only", "__cohort_values__",
                       "ce.charttime>=s.episode_start", "ce.charttime<s.t0",
                       "greatest(ce.charttime,ce.storetime)<=s.t0",
                       "not nmb_active and not deep_sedation_active",
                       "order by subject_id,charttime desc",
                       "extract(epoch from c.t0-g.gcsm_event_time)/3600.0", "rollback;"):
            self.assertIn(phrase, sql)
        self.assertNotIn("interval '6 hours'", sql)

    def test_design_and_extension(self):
        self.assertEqual(core.C2_COLUMNS, definition("CORE_DESIGN_ORDER.json"))
        self.assertEqual(core.C2_COLUMNS[15:18], self.names)
        with (DEFS / "EXTENSION_FIELD_DICTIONARY.csv").open(
                encoding="utf-8-sig", newline="") as file:
            columns = [r["column_name"] for r in csv.DictReader(file)]
        self.assertEqual(len(columns), 156)
        self.assertEqual(len(set(columns)), 156)
        self.assertNotIn("gcsm_freshness_hours", columns)
        self.assertTrue(set(core.C2_COLUMNS).isdisjoint(columns))
        self.assertEqual(core.maximum_m2_width(len(core.C2_COLUMNS), len(columns)), 176)

    def test_motor_transform(self):
        rows = [sample(i, lag) for i, lag in enumerate((1, 2, 4, 6, 12, 48), 1)]
        rows.append(sample(None, None, 1))
        # Only the first three synthetic examples determine the placeholders.
        matrix, names, meta = core.generate_c2_design(rows, [0, 1, 2])
        expected = [[1, 1, 0], [2, 2, 0], [3, 4, 0], [4, 6, 0],
                    [5, 12, 0], [6, 48, 0], [2, 2, 1]]
        self.assertEqual(names[15:18], self.names)
        self.assertEqual([row[15:18] for row in matrix], expected)
        self.assertEqual(self.motor["model_columns"], self.names)
        # A tiny hand-built transform state isolates this group. No fit is run.
        state = dict(groups=[self.motor], group_columns={"terminal_gcsm": self.names},
                     final_columns=self.names, extension_columns=[],
                     gcsm_medians=[meta["gcsm_score_median"], meta["gcsm_age_median"]])
        np.testing.assert_array_equal(self.pp.transform_preprocessor(state, rows), expected)

    def test_invalid_motor_values(self):
        for values in ((0, 1, 0), (7, 1, 0), (2.5, 1, 0), (5, 0, 0), (5, -1, 0),
                       (3, float("nan"), 0), (None, 3, 1), (6, None, 1),
                       (None, None, 0), (6, 3, 1)):
            row = sample(*values)
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    core.generate_c2_design([sample(5, 2), row], [0])
                with self.assertRaises(ValueError):
                    revision._validate_group(row, self.motor)

    def test_field_accounting_and_grid(self):
        projected = definition("MANUAL_GROUP_SPEC.json")
        self.assertEqual(projected["budgets"], self.spec["budgets"])
        self.assertEqual(len(projected["groups"]), len(self.spec["groups"]))
        for public, runtime in zip(projected["groups"], self.spec["groups"]):
            for key in ("id", "source", "kind", "order", "raw_columns", "model_columns",
                        "manual_fields", "manual_field_count", "binary_columns"):
                self.assertEqual(public[key], runtime[key], (public["id"], key))
        self.assertEqual(self.spec["budgets"], [6, 11, 14])
        self.assertEqual(self.selection.BUDGETS, (6, 11, 14))
        self.assertEqual(self.runner.BUDGETS, self.selection.BUDGETS)
        self.assertEqual(self.motor["manual_fields"], self.names[:2])
        self.assertEqual(self.motor["manual_field_units"][self.names[1]], "h")
        self.assertEqual(set(self.selected), {"6", "11", "14"})
        for budget, model in self.selected.items():
            groups = model["effective_selected_groups"]
            fields = revision.selected_manual_fields(groups, self.spec)
            self.assertEqual(fields, model["manual_fields"])
            self.assertEqual(len(fields), int(budget))
            self.assertIn(model["selected_candidate"], self.runner.gbst_grid())
            self.assertEqual(model["selected_candidate"]["min_samples_leaf"], 64)
        self.assertEqual(len(self.selected["11"]["effective_selected_groups"]), 9)
        self.assertIn("wbc_absolute_last", self.selected["11"]["manual_fields"])
        self.assertIn("wpr_wbc", self.selected["11"]["manual_fields"])

    def test_paired_and_independent_counts(self):
        # These two unchanged groups use the common manual input adapter.
        groups = ["wpr", "wbc_absolute_last"]
        payload = dict(wpr_wbc=8, wpr_platelet=128, wbc_absolute_last=11)
        row = revision.original.manual_row(payload, groups, self.spec)
        self.assertAlmostEqual(row["log2_wpr"], -4.0)
        self.assertEqual(row["wbc_absolute_last"], 11)
        payload["wpr_platelet"] = None
        with self.assertRaises(ValueError):
            revision.original.manual_row(payload, groups, self.spec)
        payload["wpr_wbc"] = None
        row = revision.original.manual_row(payload, groups, self.spec)
        self.assertIsNone(row["log2_wpr"])
        self.assertEqual(row["wpr_unavailable"], 1)
        self.assertEqual(row["wbc_absolute_last"], 11)

    def test_ranking(self):
        # Tie broken in registry order; oversize group skipped, shared inputs
        # counted once, negative evidence retained and inactive group excluded.
        fixture = dict(groups=[dict(id=g, manual_fields=list(fields))
                               for g, fields in zip("abcde", ("xy", "z", "x", "w", "q"))])
        evidence = [dict(group=g, heldout_n=10, delta=d)
                    for g, d in zip("bacd", (1, 1, 0, -1))]
        ranked = self.selection.aggregate_importance(evidence, fixture, (1, 2, 3, 4))
        self.assertEqual(ranked["ordered_groups"], list("abcd"))
        self.assertEqual(ranked["inactive_groups"], ["e"])
        self.assertEqual(ranked["selected"], {"1": ["b"], "2": ["a", "c"],
                                             "3": list("abc"), "4": list("abcd")})

    def test_native_risk_schema(self):
        self.assertEqual(self.metrics.STREAMS,
                         ("COMPLETE_M2_GBST", "COMPACT_6", "COMPACT_11", "COMPACT_14"))
        outcomes = {"death_90d": [0, 1], "death_180d": [1, 1]}
        arrays = {k: np.tile([[0.1, 0.2], [0.2, 0.2]], (10, 1, 1))
                  for k in self.metrics.STREAMS}
        self.metrics.validate_inputs(arrays, outcomes)
        for invalid in ([0.2, 0.1], [-0.1, 0.2], [0.1, 1.1], [np.nan, 0.1]):
            arrays["COMPACT_11"][0, 0] = invalid
            with self.assertRaises(ValueError):
                self.metrics.validate_inputs(arrays, outcomes)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Do not use optimized mode: adapter guards require assertions.")
    unittest.main(verbosity=2)
