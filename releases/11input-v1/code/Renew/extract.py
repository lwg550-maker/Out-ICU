from pathlib import Path
import pandas as pd
here=Path(__file__).resolve().parent
base=here.parent
root=base/'CORRECTED_REPRODUCTION_20261106/01_PUBLIC_UPLOAD/01_REVIEWED_AGGREGATE/attachments/Supplementary_Data_1'
src=(root/'CORE_NEURO_WPR.sql').read_text(encoding='utf-8')
m=pd.read_csv(base/'data/cohort_correction_20261105/FORMAL_PREFIT_MASTER_N3244.csv')
assert len(m)==m.subject_id.nunique()==3244
v=",\n".join(f"({int(r.subject_id)},{int(r.hadm_id)},timestamp '{pd.Timestamp(r.episode_start)}',timestamp '{pd.Timestamp(r.t0)}')" for r in m.itertuples())
prefix=src[src.index('WITH cohort'):src.index(', pupil_raw')].replace('__COHORT_VALUES__',v)
block=src[src.index(', gcs_raw AS'):src.index(', wpr_specimens AS')]
assert block.count("s.t0-interval '6 hours'")==2 and block.count("c.t0-interval '6 hours'")==2
block=block.replace("s.t0-interval '6 hours'",'s.episode_start').replace("c.t0-interval '6 hours'",'c.episode_start')
sql="BEGIN TRANSACTION READ ONLY;\nSET LOCAL statement_timeout='12min';\n"+prefix+block+"""
SELECT c.subject_id,c.hadm_id,g.selected_gcsm,g.gcsm_unassessable,g.gcsm_event_time,g.gcsm_availability_time,
       extract(epoch FROM c.t0-g.gcsm_event_time)/3600.0 AS gcsm_assessment_age_hours,
       g.gcsm_candidate_n,g.gcsm_interfered_n,g.gcsm_assessability_reason
FROM cohort c JOIN gcs g USING(subject_id) ORDER BY c.subject_id;
ROLLBACK;
"""
(here/'private').mkdir(exist_ok=True)
(here/'private/gcsm_extract.sql').write_text(sql,encoding='utf-8')
