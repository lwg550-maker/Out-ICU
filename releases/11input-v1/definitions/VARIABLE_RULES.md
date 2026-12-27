# Predictor rules | 11input-v1

## Index time and clinical sequence

Use the end of the index continuous ICU episode as t0. Assign the development and same-center later-era sets by the patient's MIMIC-IV anchor-year group (2008–2019 vs 2020–2022 groups), not by sorting shifted timestamps. See [the workflow](../docs/REPRODUCTION.md) for the cohort, adjudication and access requirements.

- C0: admission age (two spline basis columns), sex and prior Charlson index without age points.
- C1: C0 plus completed red-cell volume, non-red-cell transfusion, vasopressor exposure, invasive ventilation duration, intracranial pressure monitoring or CSF diversion, cranial operation and ICU episode length.
- C2: C1 plus modified non-neurologic organ score and same-window abnormal domain count, pupillary findings and assessability, last motor assessment and its timing/assessability, and log2 WBC-to-platelet ratio (WPR) and availability. See the [core dictionary](CORE_VARIABLE_DICTIONARY.csv), [design matrix](CORE_MATRIX_SPEC.csv) and [ordered names](CORE_DESIGN_ORDER.json). C0, C1 and C2 use 4, 11 and 20 design columns respectively.
- The electronic-record extension adds [40 candidate signals](EXTENSION_SIGNALS.csv), [156 representations](EXTENSION_REPRESENTATIONS.csv) and [their types](EXTENSION_FIELD_DICTIONARY.csv) before training-partition screening. The old freshness field `gcsm_freshness_hours` is not a second predictor.

## Neurologic measurements

**Early total GCS** uses the first reliable simultaneous eye/verbal/motor assessment in the first six ICU hours and before t0, available by t0. The six-hour rule for the early assessment does not limit the last motor score.

**Last reliable GCS-M** uses the [read-only query template](gcsm_episode_read_only.sql). Search the index episode from its start (inclusive) up to t0 (exclusive); require availability by t0. For coincident values use the lower eligible score. Apply the neuromuscular blockade and deep-sedation rules in the query. Elapsed hours are computed from the examination timestamp, not the entry timestamp: seconds between the examination and t0 divided by 3600.

The raw motor input is 1–6. If no reliable examination is available, both score and hours are missing, and the derived unassessable flag is one. The training subset supplies separate median placeholders. Cox uses linear numeric terms; trees can split on the numeric inputs. The five inner training partitions in which the unassessable column is constant zero are enumerated in [renew_engine.py](../code/Renew/renew_engine.py); the Cox coefficient is fixed at zero in these partitions only. Trees retain the column. Do not pre-bin the scores.

## Eleven manual fields

| Field | Unit / qualification |
|---|---|
| Age | Admission age in years |
| Prior Charlson | Prior completed admissions, points excluding age |
| Last reliable motor score | GCS-M 1–6, or unassessable |
| Time since that examination | Hours, strictly positive if assessed; otherwise absent |
| WBC for WPR | 10⁹/L, latest eligible same-specimen pair in final 24 h |
| Platelets for WPR | 10⁹/L, same specimen; provide both positive counts or neither |
| Early total GCS | 3–15; see above |
| Last SpO₂ | Percent; final 48 h of the episode |
| Last independent WBC | 10⁹/L (numerically equal to K/µL); final 48 h, selected independently of WPR |
| Last blood urea nitrogen | mg/dL, not urea; final 48 h |
| Last INR | Ratio; final 48 h |

Verify event time and availability before entry. Optional missing observations are not normal findings. The 11 fields correspond to nine groups. Their [candidate mapping](MANUAL_GROUP_SPEC.json) contains 14 potential columns. After training-only processing the [locked design](LOCKED_11_DESIGN_ORDER.json) contains **13**: it retains `gcsm_unassessable` but not `initial_gcs_unassessable`. Do not use the registry alone to infer final column order. [SELECTED_INPUTS.json](SELECTED_INPUTS.json) specifies each full-development budget, with the selected hyperparameters but without fitted values. The 14-field alternative adds the modified organ score, affected domain count and glucose.
