-- Ingest (wrap each COPY in a Snowpipe for continuous loading), then validate and stage.
USE SCHEMA skypoints;

COPY INTO raw_member (line, source_file, line_no)
  FROM (SELECT $1, 
               METADATA$FILENAME, 
               METADATA$FILE_ROW_NUMBER FROM @landing)
  FILE_FORMAT = (FORMAT_NAME = 'ff_line') PATTERN = '.*SKYPOINTS_MEMBER_.*';

COPY INTO raw_redemption (payload, source_file)
  FROM (SELECT $1, 
               METADATA$FILENAME FROM @landing)
  FILE_FORMAT = (FORMAT_NAME = 'ff_json') PATTERN = '.*SKYPOINTS_REDEMPTION_.*';

-- Expects the 10-column layout of the sample header. as_of drives Age and Stale_Member.
CREATE OR REPLACE PROCEDURE load_stage(as_of DATE) RETURNS STRING LANGUAGE SQL AS
$$
BEGIN
  CREATE OR REPLACE TEMPORARY TABLE parsed (
    source_file STRING, 
    line_no NUMBER, 
    cols NUMBER, 
    name STRING, 
    id STRING, 
    enroll STRING,
    flight STRING, 
    tier STRING, 
    agent STRING, 
    state STRING, 
    country_raw STRING, 
    dob_raw STRING,
    active STRING, 
    country STRING, 
    enroll_dt DATE, 
    flight_dt DATE, 
    dob DATE, 
    feed_ts TIMESTAMP_NTZ,
    reject_rule STRING);

  BEGIN TRANSACTION;
  INSERT INTO parsed
  WITH s AS (
    SELECT source_file, 
           line_no, 
           SPLIT(RTRIM(line, '\r'), '|') p
    FROM raw_member_stream WHERE line LIKE '|D|%'),
  f AS (
    SELECT source_file, 
           line_no, 
           ARRAY_SIZE(p) - 2 cols,
           NULLIF(TRIM(p[2]::STRING),'') name, 
           NULLIF(TRIM(p[3]::STRING),'') id,
           p[4]::STRING enroll, 
           p[5]::STRING flight, 
           NULLIF(TRIM(p[6]::STRING),'') tier,
           p[7]::STRING agent, 
           p[8]::STRING state, 
           UPPER(TRIM(p[9]::STRING)) country_raw,
           p[10]::STRING dob_raw, 
           NULLIF(TRIM(p[11]::STRING),'') active
    FROM s),
  t AS (
    SELECT f.*, 
           c.country,
           IFF(REGEXP_LIKE(enroll,'[0-9]{8}'), TRY_TO_DATE(enroll,'YYYYMMDD'), NULL) enroll_dt,
           IFF(REGEXP_LIKE(flight,'[0-9]{8}'), TRY_TO_DATE(flight,'YYYYMMDD'), NULL) flight_dt,
           IFF(REGEXP_LIKE(dob_raw,'[0-9]{8}'), TRY_TO_DATE(dob_raw,'MMDDYYYY'), NULL) dob,
           TRY_TO_TIMESTAMP_NTZ(REGEXP_SUBSTR(source_file,'[0-9]{8}_[0-9]{6}'),'YYYYMMDD_HH24MISS') feed_ts
    FROM f LEFT JOIN ref_country c ON c.alias = f.country_raw)
  SELECT source_file, 
         line_no, 
         cols, 
         name, 
         id, 
         enroll, 
         flight, 
         tier, 
         agent, 
         state, 
         country_raw,
         dob_raw, 
         active, 
         country, 
         enroll_dt, 
         IFF(flight_dt > :as_of, NULL, flight_dt),
         IFF(dob > :as_of OR YEAR(:as_of) - YEAR(dob) > 120, NULL, dob), feed_ts,
    CASE WHEN cols <> 10 THEN 'malformed_row'
         WHEN name IS NULL OR id IS NULL THEN 'mandatory_missing'
         WHEN enroll_dt IS NULL OR enroll_dt > :as_of THEN 'invalid_enrollment_date'
         WHEN country IS NULL THEN 'unknown_country'
         WHEN LENGTH(name) > 255 OR LENGTH(id) > 18 OR LENGTH(tier) > 5
           OR LENGTH(agent) > 255 OR LENGTH(state) > 5 OR LENGTH(active) > 1 THEN 'length_exceeded'
         WHEN feed_ts IS NULL THEN 'bad_file_name'
    END
  FROM t;

  INSERT INTO dq_issue (source_file, 
                        line_no, 
                        record_key, 
                        severity, 
                        rule)
    SELECT source_file, 
           line_no, id, 
           'reject', 
           reject_rule 
    FROM parsed WHERE reject_rule IS NOT NULL
    UNION ALL
    SELECT source_file, 
           line_no, id, 
           'warn', 
           'dob_unavailable' 
    FROM parsed
    WHERE reject_rule IS NULL AND dob IS NULL
    UNION ALL
    SELECT source_file, 
           line_no, 
           id, 
           'warn', 
           'flight_before_enrollment' 
    FROM parsed
    WHERE reject_rule IS NULL AND flight_dt < enroll_dt
    UNION ALL
    SELECT source_file, 
           line_no, 
           id, 
           'warn', 
           'unknown_tier' 
    FROM parsed
    WHERE reject_rule IS NULL AND tier NOT IN ('PLT','GLD','SLV');

  INSERT INTO stg_member
    SELECT id, 
           name, 
           enroll_dt, 
           flight_dt, 
           tier, 
           agent, 
           state, 
           country, 
           dob, 
           active,
           DATEDIFF(year, dob, :as_of)- IFF(MONTH(:as_of)*100 + DAY(:as_of) < MONTH(dob)*100 + DAY(dob), 1, 0),
           DATEDIFF(day, flight_dt, :as_of) > 90,
           feed_ts, 
           source_file, 
           line_no
    FROM parsed 
    WHERE reject_rule IS NULL;
  COMMIT;
  RETURN 'ok';
EXCEPTION
  WHEN OTHER THEN ROLLBACK; RAISE;
END;
$$;
