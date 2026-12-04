from datetime import date

import pytest

from skypoints.parsing import parse_date, read_pipe
from skypoints.validation import validate_member

AS_OF = date(2024, 1, 15)


def member(**changes):
    record = dict(member_name="Elena", member_id="1", enrollment_date="20101012",
                  last_flight_date="20121013", tier_code="GLD", country="USA",
                  dob="03251985", is_active="A")
    record.update(changes)
    return record


def rules(issues):
    return {rule for _, rule, _ in issues}


def test_clean_record_has_no_issues():
    clean, issues = validate_member(member(), AS_OF)
    assert clean["dob"] == date(1985, 3, 25) and issues == []


@pytest.mark.parametrize("field", ["member_name", "member_id", "enrollment_date"])
def test_mandatory_fields_reject(field):
    assert validate_member(member(**{field: None}), AS_OF)[0] is None


def test_impossible_enrollment_date_rejects():
    clean, issues = validate_member(member(enrollment_date="2021-13-13"), AS_OF)
    assert clean is None and "invalid_date" in rules(issues)


def test_literal_null_dob_loads_with_warning():
    clean, issues = validate_member(member(dob="NULL"), AS_OF)
    assert clean["dob"] is None and "dob_unavailable" in rules(issues)


def test_integer_date_regains_leading_zero():
    assert parse_date(1052022, "%m%d%Y")[0] == date(2022, 1, 5)


def test_country_alias_and_unknown():
    assert validate_member(member(country="PHIL"), AS_OF)[0]["country"] == "PHL"
    assert validate_member(member(country="ZZZ"), AS_OF)[0] is None


def test_ambiguous_dob_flagged():
    assert "ambiguous_dob" in rules(validate_member(member(dob="03051985"), AS_OF)[1])


def test_shifted_row_is_a_structural_error(tmp_path):
    path = tmp_path / "f.txt"
    path.write_text("|H|Member_Name|Member_Id|Country\n|D|Ravi|2\n")
    assert "expected 3 columns" in next(read_pipe(path))[2]
