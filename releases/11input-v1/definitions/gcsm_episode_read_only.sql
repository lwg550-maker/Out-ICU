BEGIN TRANSACTION READ ONLY;
SET LOCAL statement_timeout='12min';
WITH cohort(subject_id, hadm_id, episode_start, t0) AS MATERIALIZED (
  VALUES __COHORT_VALUES__
), stays AS MATERIALIZED (
  SELECT c.subject_id,c.hadm_id,c.episode_start,c.t0,i.stay_id
  FROM cohort c JOIN mimiciv_icu.icustays i USING(subject_id,hadm_id)
  WHERE i.intime<c.t0 AND coalesce(i.outtime,c.t0)>c.episode_start
), gcs_raw AS MATERIALIZED (
  SELECT s.subject_id,s.hadm_id,s.t0,ce.charttime,max(ce.storetime) AS storetime,min(ce.valuenum)::int AS gcsm
  FROM stays s CROSS JOIN LATERAL (
    SELECT charttime,storetime,valuenum
    FROM mimiciv_icu.chartevents ce
    WHERE ce.stay_id=s.stay_id AND ce.itemid=223901
      AND ce.charttime>=s.episode_start AND ce.charttime<s.t0
      AND ce.valuenum BETWEEN 1 AND 6
      AND greatest(ce.charttime,ce.storetime)<=s.t0
  ) ce
  GROUP BY s.subject_id,s.hadm_id,s.t0,ce.charttime
), rass_deep AS MATERIALIZED (
  SELECT DISTINCT s.subject_id,ce.charttime
  FROM stays s CROSS JOIN LATERAL (
    SELECT charttime FROM mimiciv_icu.chartevents ce
    WHERE ce.stay_id=s.stay_id AND ce.itemid=228096
      AND ce.charttime>=s.episode_start AND ce.charttime<s.t0
      AND ce.valuenum<=-4 AND greatest(ce.charttime,ce.storetime)<=s.t0
  ) ce
), nmb_intervals AS MATERIALIZED (
  SELECT c.subject_id,e.starttime,e.endtime
  FROM cohort c JOIN mimiciv_icu.inputevents e ON e.hadm_id=c.hadm_id
  WHERE e.itemid IN (221555,222062,229233)
    AND e.starttime<c.t0 AND e.endtime>c.episode_start
    AND e.storetime<=c.t0 AND coalesce(e.rate,e.amount,0)>0
    AND e.statusdescription NOT IN ('Paused','Bolus')
), sedation_intervals AS MATERIALIZED (
  SELECT c.subject_id,e.starttime,e.endtime
  FROM cohort c JOIN mimiciv_icu.inputevents e ON e.hadm_id=c.hadm_id
  WHERE e.itemid IN (221668,222168,225150,229420)
    AND e.starttime<c.t0 AND e.endtime>c.episode_start
    AND e.storetime<=c.t0 AND coalesce(e.rate,e.amount,0)>0
    AND e.statusdescription NOT IN ('Paused','Bolus')
), gcs_interference AS (
  SELECT g.*,
    EXISTS (
      SELECT 1 FROM nmb_intervals e
      WHERE e.subject_id=g.subject_id AND e.starttime<=g.charttime AND e.endtime>g.charttime
    ) AS nmb_active,
    (
      EXISTS (
        SELECT 1 FROM rass_deep r
        WHERE r.subject_id=g.subject_id AND r.charttime=g.charttime
      )
      AND EXISTS (
        SELECT 1 FROM sedation_intervals e
        WHERE e.subject_id=g.subject_id AND e.starttime<=g.charttime AND e.endtime>g.charttime
      )
    ) AS deep_sedation_active
  FROM gcs_raw g
), gcs_reliable AS (
  SELECT DISTINCT ON (subject_id) subject_id,gcsm,charttime,storetime
  FROM gcs_interference WHERE NOT nmb_active AND NOT deep_sedation_active
  ORDER BY subject_id,charttime DESC
), gcs_any AS (
  SELECT subject_id,count(*) AS candidate_n,
         count(*) FILTER (WHERE nmb_active OR deep_sedation_active) AS interfered_n,
         max(charttime) AS latest_candidate_time,max(storetime) AS latest_candidate_availability
  FROM gcs_interference GROUP BY subject_id
), gcs AS (
  SELECT c.subject_id,
    CASE WHEN r.gcsm=6 THEN '6'
         WHEN r.gcsm BETWEEN 4 AND 5 THEN '4-5'
         WHEN r.gcsm BETWEEN 1 AND 3 THEN '1-3'
         ELSE 'unassessable' END AS gcsm_category,
    coalesce((r.gcsm BETWEEN 4 AND 5)::int,0) AS gcsm_4_5,
    coalesce((r.gcsm BETWEEN 1 AND 3)::int,0) AS gcsm_1_3,
    (r.gcsm IS NULL)::int AS gcsm_unassessable,
    r.gcsm AS selected_gcsm,r.charttime AS gcsm_event_time,
    greatest(r.charttime,r.storetime) AS gcsm_availability_time,
    coalesce(a.candidate_n,0) AS gcsm_candidate_n,coalesce(a.interfered_n,0) AS gcsm_interfered_n,
    CASE WHEN r.gcsm IS NOT NULL THEN 'reliable'
         WHEN coalesce(a.candidate_n,0)=0 THEN 'no_record'
         ELSE 'all_candidates_treatment_interfered' END AS gcsm_assessability_reason
  FROM cohort c LEFT JOIN gcs_reliable r USING(subject_id) LEFT JOIN gcs_any a USING(subject_id)
)
SELECT c.subject_id,c.hadm_id,g.selected_gcsm,g.gcsm_unassessable,g.gcsm_event_time,g.gcsm_availability_time,
       extract(epoch FROM c.t0-g.gcsm_event_time)/3600.0 AS gcsm_assessment_age_hours,
       g.gcsm_candidate_n,g.gcsm_interfered_n,g.gcsm_assessability_reason
FROM cohort c JOIN gcs g USING(subject_id) ORDER BY c.subject_id;
ROLLBACK;
