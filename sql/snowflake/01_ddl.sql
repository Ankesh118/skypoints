-- Raw / landing, staging, current-state and country tables. Not yet run on a live account.
CREATE SCHEMA IF NOT EXISTS skypoints;
USE SCHEMA skypoints;

CREATE TABLE IF NOT EXISTS raw_member (
  line STRING, 
  source_file STRING, 
  line_no NUMBER,
  loaded_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()::TIMESTAMP_NTZ);

CREATE TABLE IF NOT EXISTS raw_redemption (
  payload VARIANT, 
  source_file STRING,
  loaded_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()::TIMESTAMP_NTZ);

CREATE TABLE IF NOT EXISTS stg_member (
  member_id VARCHAR(18) NOT NULL, 
  member_name VARCHAR(255) NOT NULL,
  enrollment_date DATE NOT NULL, 
  last_flight_date DATE, 
  tier_code VARCHAR(5),
  agent_name VARCHAR(255), 
  state VARCHAR(5), 
  country VARCHAR(5) NOT NULL,
  dob DATE, 
  is_active VARCHAR(1), 
  age NUMBER(3), 
  stale_member BOOLEAN,
  feed_ts TIMESTAMP_NTZ NOT NULL, 
  source_file STRING, 
  line_no NUMBER)
CLUSTER BY (TO_DATE(feed_ts));

CREATE TABLE IF NOT EXISTS member_current LIKE stg_member;
ALTER TABLE member_current CLUSTER BY (country, member_id);
CREATE TRANSIENT TABLE IF NOT EXISTS work_member LIKE stg_member;

CREATE TABLE IF NOT EXISTS table_ind LIKE stg_member;
CREATE TABLE IF NOT EXISTS table_usa LIKE stg_member;
CREATE TABLE IF NOT EXISTS table_aus LIKE stg_member;
CREATE TABLE IF NOT EXISTS table_phl LIKE stg_member;
CREATE TABLE IF NOT EXISTS table_can LIKE stg_member;

CREATE TABLE IF NOT EXISTS ref_country (alias VARCHAR, country VARCHAR);
INSERT OVERWRITE INTO ref_country VALUES
  ('USA','USA'),('US','USA'),('IND','IND'),('IN','IND'),('AUS','AUS'),('AU','AUS'),
  ('PHL','PHL'),('PHIL','PHL'),('CAN','CAN'),('CA','CAN');

CREATE TABLE IF NOT EXISTS dq_issue (
  source_file STRING, 
  line_no NUMBER, 
  record_key STRING, 
  severity STRING, 
  rule STRING,
  logged_at TIMESTAMP_NTZ DEFAULT CURRENT_TIMESTAMP()::TIMESTAMP_NTZ);

CREATE TABLE IF NOT EXISTS redemption (
  txn_id STRING NOT NULL, 
  member_id STRING NOT NULL, 
  feed_date DATE, 
  txn_date DATE,
  partner STRING, 
  miles_redeemed NUMBER(12,0), 
  status STRING, 
  source_file STRING)
CLUSTER BY (txn_date);

CREATE STREAM IF NOT EXISTS raw_member_stream ON TABLE raw_member APPEND_ONLY = TRUE;
CREATE STREAM IF NOT EXISTS stg_member_stream ON TABLE stg_member APPEND_ONLY = TRUE;
CREATE STREAM IF NOT EXISTS raw_redemption_stream ON TABLE raw_redemption APPEND_ONLY = TRUE;

CREATE FILE FORMAT IF NOT EXISTS ff_line TYPE = CSV FIELD_DELIMITER = NONE;
CREATE FILE FORMAT IF NOT EXISTS ff_json TYPE = JSON STRIP_OUTER_ARRAY = TRUE;
CREATE STAGE IF NOT EXISTS landing;
