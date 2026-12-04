"""Local reference implementation of the pipeline on DuckDB (production DDL: sql/snowflake)."""
import argparse
import json
from datetime import date
from pathlib import Path

import duckdb

from .parsing import feed_timestamp, parse_date, read_excel, read_pipe
from .validation import COUNTRY_ALIASES, validate_member

COUNTRIES = sorted(set(COUNTRY_ALIASES.values()))
STALE_DAYS = 90
STATUSES = {"COMPLETED", "PENDING", "CANCELLED"}
COLUMNS = ("member_id", "member_name", "enrollment_date", "last_flight_date", "tier_code",
           "agent_name", "state", "country", "post_code", "dob", "is_active", "member_type")

MEMBER_DDL = """member_id VARCHAR, member_name VARCHAR, enrollment_date DATE,
  last_flight_date DATE, tier_code VARCHAR, agent_name VARCHAR, state VARCHAR, country VARCHAR,
  post_code VARCHAR, dob DATE, is_active VARCHAR, member_type VARCHAR, age INTEGER,
  stale_member BOOLEAN, feed_ts TIMESTAMP, source_file VARCHAR, line_no INTEGER"""


def connect(path=":memory:"):
    db = duckdb.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS raw_member(source_file VARCHAR, line_no INTEGER, raw VARCHAR)")
    db.execute(f"CREATE TABLE IF NOT EXISTS stg_member({MEMBER_DDL})")
    db.execute(f"CREATE TABLE IF NOT EXISTS member_current({MEMBER_DDL})")
    db.execute("""CREATE TABLE IF NOT EXISTS dq_issue(source_file VARCHAR, line_no INTEGER,
        record_key VARCHAR, severity VARCHAR, rule VARCHAR, detail VARCHAR)""")
    db.execute("""CREATE TABLE IF NOT EXISTS redemption(txn_id VARCHAR PRIMARY KEY, member_id VARCHAR,
        feed_date DATE, txn_date DATE, partner VARCHAR, miles_redeemed BIGINT, status VARCHAR,
        source_file VARCHAR)""")
    db.execute("CREATE TABLE IF NOT EXISTS load_log(source_file VARCHAR PRIMARY KEY)")
    return db


def age_on(dob, as_of):
    if dob is None:
        return None
    return as_of.year - dob.year - ((as_of.month, as_of.day) < (dob.month, dob.day))


def _loaded(db, name):
    return db.execute("SELECT 1 FROM load_log WHERE source_file = ?", [name]).fetchone() is not None


def _log(db, name, line_no, key, issues):
    for severity, rule, detail in issues:
        db.execute("INSERT INTO dq_issue VALUES (?,?,?,?,?,?)",
                   [name, line_no, key, severity, rule, detail])


def load_members(db, path, as_of, country=None):
    """Load one member file atomically. Re-running the same file is a no-op."""
    name = Path(path).name
    if _loaded(db, name):
        return 0
    source = "excel" if country else "pipe"
    rows = read_excel(path, country) if country else (read_pipe(path))
    # Legacy extracts carry no timestamp, so they rank below any timestamped feed.
    feed_ts = None if country else feed_timestamp(path)
    db.execute("BEGIN")
    try:
        loaded, seen = 0, set()
        for line_no, record, error in rows:
            db.execute("INSERT INTO raw_member VALUES (?,?,?)", [name, line_no, record["raw"]])
            if error:
                _log(db, name, line_no, None, [("reject", "malformed_row", error)])
                continue
            clean, issues = validate_member(record, as_of, source)
            key = record.get("member_id")
            if clean:
                if clean["member_id"] in seen:
                    issues.append(("warn", "duplicate_key_in_file", "latest record wins"))
                seen.add(clean["member_id"])
                stale = (None if clean["last_flight_date"] is None
                         else (as_of - clean["last_flight_date"]).days > STALE_DAYS)
                values = [clean[c] for c in COLUMNS]
                values += [age_on(clean["dob"], as_of), stale, feed_ts, name, line_no]
                db.execute(f"INSERT INTO stg_member VALUES ({','.join('?' * len(values))})", values)
                loaded += 1
            _log(db, name, line_no, key, issues)
        _merge_current(db, name)
        db.execute("INSERT INTO load_log VALUES (?)", [name])
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    publish_countries(db)
    return loaded


def _merge_current(db, name):
    """Latest record wins: newest feed, then newest flight, enrollment and line number."""
    db.execute("""
      CREATE OR REPLACE TEMP TABLE candidates AS
      SELECT * FROM stg_member WHERE source_file = $f
      UNION ALL
      SELECT * FROM member_current WHERE member_id IN
        (SELECT member_id FROM stg_member WHERE source_file = $f)""", {"f": name})
    db.execute("DELETE FROM member_current WHERE member_id IN (SELECT member_id FROM candidates)")
    db.execute("""
      INSERT INTO member_current
      SELECT * FROM candidates
      QUALIFY row_number() OVER (PARTITION BY member_id ORDER BY
        feed_ts DESC NULLS LAST, last_flight_date DESC NULLS LAST,
        enrollment_date DESC, line_no DESC) = 1""")


def publish_countries(db):
    for code in COUNTRIES:  # fixed whitelist, safe to interpolate
        db.execute(f"CREATE OR REPLACE TABLE table_{code.lower()} AS "
                   f"SELECT * FROM member_current WHERE country = '{code}'")


def load_redemptions(db, path):
    """Accepts one JSON object, an array of them, or newline-delimited objects."""
    name = Path(path).name
    if _loaded(db, name):
        return 0
    text = Path(path).read_text(encoding="utf-8-sig").strip()
    try:
        documents = json.loads(text)
    except json.JSONDecodeError:
        documents = [json.loads(line) for line in text.splitlines() if line.strip()]
    documents = documents if isinstance(documents, list) else [documents]
    db.execute("BEGIN")
    try:
        loaded = 0
        for doc_no, doc in enumerate(documents, 1):
            for txn in doc.get("redemptions") or []:
                issues = []
                member_id, txn_id = doc.get("member_id"), txn.get("txn_id")
                feed_date, feed_error = parse_date(doc.get("feed_date"), "%Y%m%d")
                txn_date, txn_error = parse_date(txn.get("txn_date"), "%Y%m%d")
                miles, status = txn.get("miles_redeemed"), txn.get("status")
                if not member_id or not txn_id:
                    issues.append(("reject", "mandatory_missing", "member_id/txn_id"))
                if feed_error or txn_error or not feed_date or not txn_date:
                    issues.append(("reject", "invalid_date", "feed_date/txn_date"))
                elif txn_date > feed_date:
                    issues.append(("warn", "txn_after_feed_date", str(txn_date)))
                if type(miles) is not int or miles <= 0:
                    issues.append(("reject", "invalid_miles", str(miles)))
                if status not in STATUSES:
                    issues.append(("warn", "unknown_status", str(status)))
                if not any(i[0] == "reject" for i in issues):
                    known = db.execute("SELECT 1 FROM member_current WHERE member_id = ?",
                                       [member_id]).fetchone()
                    if not known:
                        issues.append(("warn", "orphan_member", member_id))
                    db.execute("""INSERT INTO redemption VALUES (?,?,?,?,?,?,?,?)
                        ON CONFLICT (txn_id) DO UPDATE SET member_id = excluded.member_id,
                          feed_date = excluded.feed_date, txn_date = excluded.txn_date,
                          partner = excluded.partner, miles_redeemed = excluded.miles_redeemed,
                          status = excluded.status, source_file = excluded.source_file
                        WHERE excluded.feed_date >= redemption.feed_date""",
                        [txn_id, member_id, feed_date, txn_date, txn.get("partner"), miles,
                         status, name])
                    loaded += 1
                _log(db, name, doc_no, txn_id, issues)
        db.execute("INSERT INTO load_log VALUES (?)", [name])
        db.execute("COMMIT")
    except Exception:
        db.execute("ROLLBACK")
        raise
    return loaded


MEMBER_REDEMPTIONS = """
  SELECT m.member_id, 
         m.member_name, 
         m.country, 
         m.tier_code,
         count(r.txn_id) AS txn_count,
         coalesce(sum(r.miles_redeemed) FILTER (WHERE r.status = 'COMPLETED'), 0) AS completed_miles,
         coalesce(sum(r.miles_redeemed) FILTER (WHERE r.status = 'PENDING'), 0) AS pending_miles
  FROM member_current m LEFT JOIN redemption r USING (member_id)
  GROUP BY ALL ORDER BY m.member_id"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data_dir", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--db", default=":memory:")
    args = parser.parse_args(argv)
    db = connect(args.db)
    for code in COUNTRIES:
        path = args.data_dir / f"{code}.xlsx"
        if path.exists():
            load_members(db, path, args.as_of, country=code)
    for path in sorted(args.data_dir.glob("SKYPOINTS_MEMBER_*.txt")):
        load_members(db, path, args.as_of)
    publish_countries(db)
    for path in sorted(args.data_dir.glob("SKYPOINTS_REDEMPTION_*.json")):
        load_redemptions(db, path)
    for code in COUNTRIES:
        print(f"\n== table_{code.lower()}")
        db.sql(f"SELECT member_id, member_name, tier_code, dob, age, last_flight_date, stale_member "
               f"FROM table_{code.lower()} ORDER BY member_id").show(max_width=160)
    print("\n== member x redemption")
    db.sql(f"SELECT * FROM ({MEMBER_REDEMPTIONS}) WHERE txn_count > 0").show(max_width=160)
    print("\n== data quality issues")
    db.sql("SELECT source_file, line_no, record_key, severity, rule, detail FROM dq_issue "
           "ORDER BY severity, source_file, line_no").show(max_rows=100, max_width=200)


if __name__ == "__main__":
    main()
