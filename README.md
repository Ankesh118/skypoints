# SkyPoints member pipeline

Splits loyalty members into per-country tables and flattens partner redemption JSON.

## Run
    pip install -r requirements.txt
    pytest
    PYTHONPATH=src python -m skypoints.pipeline data/sample --as-of 2026-12-04

## Layout
- `src/skypoints/`: local reference implementation (Python + DuckDB), covered by tests
- `sql/snowflake/`: production design (run 01 to 05 in order). **Not yet run on a Snowflake account.**
- `docs/data_issues.md`: data problems found and assumptions made

## Flow
files -> raw (as received) -> validate -> staging (+ age, stale_member) -> member_current
(latest wins) -> country tables. Rejected rows and warnings go to `dq_issue`.

## Scale (billions of rows per day)
- Snowpipe with many compressed files of about 100-250 MB; separate load and transform warehouses.
- Streams and tasks process only new rows; MERGE touches only members in the batch.
- Clustering on feed date (staging) and country, member (current). Check pruning before keeping it.
- Raw and staging need a retention policy.
- At this volume, country secure views or row access policies over `member_current` would avoid
  storing and rewriting five copies. Physical tables are built because the brief asks for them.

## Joining redemptions to members
`redemption.member_id = member_current.member_id`, many to one. Use `member_current` so a member
who moved keeps their history. Aggregate before joining; keep orphans and re-check them later.

## Limits
- Age and stale_member are as of the load date; production reporting should recompute them in a view.
- Snowflake SQL applies fewer warning rules than the Python version and does not read Excel.
- A redemption `member_id` is assumed to be the pipe-feed Member ID.

## AI use
Built with Claude (AI assistant): analysis, code and tests. Review every decision before relying on it.
