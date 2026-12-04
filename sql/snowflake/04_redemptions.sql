-- Flatten the JSON feed: one row per transaction, idempotent on txn_id.
USE SCHEMA skypoints;

CREATE OR REPLACE PROCEDURE load_redemptions() RETURNS STRING LANGUAGE SQL AS
$$
BEGIN
  CREATE OR REPLACE TEMPORARY TABLE flat (
                                          txn_id STRING, 
                                          member_id STRING, 
                                          feed_date DATE, 
                                          txn_date DATE, 
                                          partner STRING,
                                          miles NUMBER(12,0), 
                                          status STRING, 
                                          source_file STRING);

  BEGIN TRANSACTION;
  INSERT INTO flat
    SELECT r.value:txn_id::STRING, s.payload:member_id::STRING,
      TRY_TO_DATE(s.payload:feed_date::STRING,'YYYYMMDD'),
      TRY_TO_DATE(r.value:txn_date::STRING,'YYYYMMDD'),
      r.value:partner::STRING, TRY_TO_NUMBER(r.value:miles_redeemed::STRING),
      r.value:status::STRING, s.source_file
    FROM raw_redemption_stream s, LATERAL FLATTEN(input => s.payload:redemptions) r;

  INSERT INTO dq_issue (source_file, 
                        record_key, 
                        severity, 
                        rule)
    SELECT source_file, 
           txn_id, 
           'reject', 
           'invalid_redemption' 
    FROM flat
    WHERE txn_id IS NULL OR member_id IS NULL OR feed_date IS NULL OR txn_date IS NULL
       OR miles IS NULL OR miles <= 0;

  MERGE INTO redemption t USING (
    SELECT * FROM flat
    WHERE txn_id IS NOT NULL AND member_id IS NOT NULL AND feed_date IS NOT NULL
      AND txn_date IS NOT NULL AND miles > 0
    QUALIFY ROW_NUMBER() OVER (PARTITION BY txn_id ORDER BY feed_date DESC, source_file DESC) = 1
  ) s ON t.txn_id = s.txn_id
  WHEN MATCHED AND s.feed_date >= t.feed_date THEN UPDATE SET
    member_id = s.member_id, feed_date = s.feed_date, txn_date = s.txn_date, partner = s.partner,
    miles_redeemed = s.miles, status = s.status, source_file = s.source_file
  WHEN NOT MATCHED THEN INSERT VALUES
    (s.txn_id, s.member_id, s.feed_date, s.txn_date, s.partner, s.miles, s.status, s.source_file);
  COMMIT;
  RETURN 'ok';
EXCEPTION
  WHEN OTHER THEN ROLLBACK; RAISE;
END;
$$;

-- Join back to the profile. Aggregate first so member rows are never multiplied.
CREATE OR REPLACE VIEW v_member_redemption AS
WITH r AS (
  SELECT member_id, 
         COUNT(*) txn_count,
         SUM(IFF(status = 'COMPLETED', miles_redeemed, 0)) completed_miles,
         SUM(IFF(status = 'PENDING', miles_redeemed, 0)) pending_miles
  FROM redemption GROUP BY member_id)
SELECT m.member_id, 
       m.member_name, 
       m.country, 
       m.tier_code,
       COALESCE(r.txn_count,0) txn_count, 
       COALESCE(r.completed_miles,0) completed_miles,
       COALESCE(r.pending_miles,0) pending_miles
FROM member_current m LEFT JOIN r ON r.member_id = m.member_id;
