import duckdb
db = duckdb.connect("skypoints.duckdb", read_only=True)
db.sql("SHOW TABLES").show()
# db.sql("SELECT * FROM member_current ORDER BY member_id").show(max_width=200)
# db.sql("SELECT * FROM table_usa").show()
# db.sql("SELECT * FROM redemption").show()
# db.sql("SELECT severity, rule, count(*) FROM dq_issue GROUP BY ALL").show()
db.sql("SELECT * FROM dq_issue").show()
db.close()
