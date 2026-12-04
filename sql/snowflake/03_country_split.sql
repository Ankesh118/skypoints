-- Incremental "latest record wins": only members in the new batch are touched.
USE SCHEMA skypoints;

CREATE OR REPLACE PROCEDURE split_by_country() RETURNS STRING LANGUAGE SQL AS
$$
BEGIN
  BEGIN TRANSACTION;
  DELETE FROM work_member;
  INSERT INTO work_member
    SELECT member_id, 
           member_name, 
           enrollment_date, 
           last_flight_date, 
           tier_code, 
           agent_name, 
           state, 
           country, 
           dob, 
           is_active, 
           age, 
           stale_member, 
           feed_ts, 
           source_file, 
           line_no
    FROM stg_member_stream
    QUALIFY ROW_NUMBER() OVER (PARTITION BY member_id ORDER BY
      feed_ts DESC, last_flight_date DESC NULLS LAST, enrollment_date DESC, line_no DESC) = 1;

  MERGE INTO member_current t USING work_member s ON t.member_id = s.member_id
  WHEN MATCHED AND (s.feed_ts > t.feed_ts OR (s.feed_ts = t.feed_ts AND
       COALESCE(s.last_flight_date,'1900-01-01') >= COALESCE(t.last_flight_date,'1900-01-01')))
    THEN UPDATE SET member_name = s.member_name, 
                    enrollment_date = s.enrollment_date, 
                    last_flight_date = s.last_flight_date, 
                    tier_code = s.tier_code, 
                    agent_name = s.agent_name, 
                    state = s.state, 
                    country = s.country, 
                    dob = s.dob, 
                    is_active = s.is_active, 
                    age = s.age, 
                    stale_member = s.stale_member, 
                    feed_ts = s.feed_ts, 
                    source_file = s.source_file, 
                    line_no = s.line_no
  WHEN NOT MATCHED THEN INSERT (member_id, 
                                member_name, 
                                enrollment_date, 
                                last_flight_date, 
                                tier_code, 
                                agent_name, 
                                state, 
                                country, 
                                dob, 
                                is_active, 
                                age, 
                                stale_member, 
                                feed_ts, 
                                source_file, 
                                line_no)
    VALUES (s.member_id, 
            s.member_name, 
            s.enrollment_date, 
            s.last_flight_date, 
            s.tier_code, 
            s.agent_name, 
            s.state, 
            s.country, 
            s.dob, 
            s.is_active, 
            s.age, 
            s.stale_member, 
            s.feed_ts, 
            s.source_file, 
            s.line_no);

  -- A move removes the member from the old country table and adds it to the new one.
  DELETE FROM table_ind WHERE member_id IN (SELECT member_id FROM work_member);
  INSERT INTO table_ind SELECT * FROM member_current
    WHERE country = 'IND' AND member_id IN (SELECT member_id FROM work_member);
  DELETE FROM table_usa WHERE member_id IN (SELECT member_id FROM work_member);
  INSERT INTO table_usa SELECT * FROM member_current
    WHERE country = 'USA' AND member_id IN (SELECT member_id FROM work_member);
  DELETE FROM table_aus WHERE member_id IN (SELECT member_id FROM work_member);
  INSERT INTO table_aus SELECT * FROM member_current
    WHERE country = 'AUS' AND member_id IN (SELECT member_id FROM work_member);
  DELETE FROM table_phl WHERE member_id IN (SELECT member_id FROM work_member);
  INSERT INTO table_phl SELECT * FROM member_current
    WHERE country = 'PHL' AND member_id IN (SELECT member_id FROM work_member);
  DELETE FROM table_can WHERE member_id IN (SELECT member_id FROM work_member);
  INSERT INTO table_can SELECT * FROM member_current
    WHERE country = 'CAN' AND member_id IN (SELECT member_id FROM work_member);
  COMMIT;
  RETURN 'ok';
EXCEPTION
  WHEN OTHER THEN ROLLBACK; RAISE;
END;
$$;
