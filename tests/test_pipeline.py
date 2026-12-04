from datetime import date
from pathlib import Path

import pytest

from skypoints.pipeline import (MEMBER_REDEMPTIONS, age_on, connect, load_members,
                                load_redemptions)

AS_OF = date(2024, 6, 1)
SAMPLE = Path(__file__).parents[1] / "data" / "sample"
HEADER = "|H|Member_Name|Member_Id|Enrollment_Date|Last_Flight_Date|Country|DOB\n"


def feed(tmp_path, stamp, *rows):
    path = tmp_path / f"SKYPOINTS_MEMBER_{stamp}_000000.txt"
    path.write_text(HEADER + "".join(f"|D|{r}\n" for r in rows))
    return path


def scalar(db, sql):
    return db.execute(sql).fetchone()[0]


def test_age_before_and_after_birthday():
    assert age_on(date(2000, 6, 2), AS_OF) == 23
    assert age_on(date(2000, 6, 1), AS_OF) == 24


@pytest.mark.parametrize("flown,expected", [("20240303", False), ("20240302", True)])
def test_stale_is_strictly_more_than_90_days(tmp_path, flown, expected):
    db = connect()
    load_members(db, feed(tmp_path, "20240601", f"A|1|20200101|{flown}|IND|01311990"), AS_OF)
    assert scalar(db, "SELECT stale_member FROM table_ind") is expected


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
def test_move_keeps_only_latest_even_if_files_arrive_late(tmp_path, order):
    files = [feed(tmp_path, "20240101", "A|1|20200101|20231201|IND|01311990"),
             feed(tmp_path, "20240201", "A|1|20200101|20240115|USA|01311990")]
    db = connect()
    for i in order:
        load_members(db, files[i], AS_OF)
    assert scalar(db, "SELECT count(*) FROM table_ind") == 0
    assert scalar(db, "SELECT count(*) FROM table_usa") == 1


def test_reload_is_idempotent(tmp_path):
    db, path = connect(), feed(tmp_path, "20240101", "A|1|20200101||IND|")
    load_members(db, path, AS_OF)
    assert load_members(db, path, AS_OF) == 0
    assert scalar(db, "SELECT count(*) FROM stg_member") == 1


def test_sample_files_end_to_end():
    db = connect()
    for code in ("AUS", "IND", "USA"):
        load_members(db, SAMPLE / f"{code}.xlsx", AS_OF, country=code)
    load_members(db, SAMPLE / "SKYPOINTS_MEMBER_20240115_060000.txt", AS_OF)
    load_redemptions(db, SAMPLE / "SKYPOINTS_REDEMPTION_20240115_060000.json")
    assert scalar(db, "SELECT count(*) FROM member_current") == 13
    assert scalar(db, "SELECT count(*) FROM dq_issue WHERE severity = 'reject'") == 1
    row = db.execute(f"SELECT * FROM ({MEMBER_REDEMPTIONS}) WHERE member_id = '223457'").fetchone()
    assert row[4:] == (2, 12000, 5000)
