-- Post-load checks (every query should return no rows) and orchestration.
USE SCHEMA skypoints;

SELECT member_id, 
       COUNT(*) 
FROM member_current GROUP BY 1 HAVING COUNT(*) > 1;
SELECT txn_id, 
       COUNT(*) 
FROM redemption GROUP BY 1 HAVING COUNT(*) > 1;

SELECT member_id, 
       COUNT(*) 
FROM (
  SELECT member_id FROM table_ind 
  UNION ALL SELECT member_id FROM table_usa
  UNION ALL SELECT member_id FROM table_aus 
  UNION ALL SELECT member_id FROM table_phl
  UNION ALL SELECT member_id FROM table_can)
GROUP BY 1 HAVING COUNT(*) > 1;

SELECT * FROM member_current
WHERE member_name IS NULL OR member_id IS NULL OR enrollment_date IS NULL;

-- Redemptions without a member profile (may resolve when a later member feed arrives).
SELECT r.* FROM redemption r LEFT JOIN member_current m ON m.member_id = r.member_id
WHERE m.member_id IS NULL;

-- Orchestration (set the warehouse name, then RESUME child tasks before the root).
CREATE OR REPLACE TASK t_stage WAREHOUSE = etl_wh SCHEDULE = '15 MINUTE'
  WHEN SYSTEM$STREAM_HAS_DATA('raw_member_stream')
  AS CALL load_stage(CURRENT_DATE());
CREATE OR REPLACE TASK t_split WAREHOUSE = etl_wh AFTER t_stage AS CALL split_by_country();
CREATE OR REPLACE TASK t_redemption WAREHOUSE = etl_wh SCHEDULE = '15 MINUTE'
  WHEN SYSTEM$STREAM_HAS_DATA('raw_redemption_stream')
  AS CALL load_redemptions();
