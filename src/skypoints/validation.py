"""Row-level rules. 'reject' quarantines the row; 'warn' loads it and logs the issue."""
from datetime import date

from .parsing import parse_date

COUNTRY_ALIASES = {"USA": "USA", "US": "USA", "IND": "IND", "IN": "IND", "AUS": "AUS",
                   "AU": "AUS", "PHL": "PHL", "PHIL": "PHL", "CAN": "CAN", "CA": "CAN"}
TIERS = {"PLT", "GLD", "SLV"}
MAX_LENGTH = {"member_name": 255, "member_id": 18, "tier_code": 5, "agent_name": 255,
              "state": 5, "country": 5, "post_code": 5, "is_active": 1}
MANDATORY = ("member_name", "member_id", "enrollment_date")


def validate_member(record, as_of: date, source="pipe"):
    """Return (clean_record or None, [(severity, rule, detail)])."""
    clean, issues = dict(record), []

    def add(severity, rule, detail):
        issues.append((severity, rule, detail))

    for field in MANDATORY:
        if clean.get(field) in (None, ""):
            add("reject", "mandatory_missing", field)

    for field, limit in MAX_LENGTH.items():
        if clean.get(field) is not None:
            clean[field] = str(clean[field]).strip()
            if len(clean[field]) > limit:
                add("reject", "length_exceeded", field)

    formats = {"enrollment_date": "%Y%m%d", "last_flight_date": "%Y%m%d", "dob": "%m%d%Y"}
    if source == "excel":
        formats = dict.fromkeys(formats, "%m%d%Y")
    for field, fmt in formats.items():
        raw = clean.get(field)
        clean[field], error = parse_date(raw, fmt)
        if error:
            add("reject" if field in MANDATORY else "warn", "invalid_date", f"{field}: {error}")
        if clean[field] and clean[field] > as_of:
            add("reject" if field in MANDATORY else "warn", "future_date", field)
            clean[field] = None
        if field == "dob" and source == "pipe" and clean[field]:
            text = str(raw)
            if int(text[:2]) <= 12 and int(text[2:4]) <= 12 and text[:2] != text[2:4]:
                add("warn", "ambiguous_dob", f"{text} read as MMDDYYYY")

    if clean["dob"] and as_of.year - clean["dob"].year > 120:
        add("warn", "implausible_dob", str(clean["dob"]))
        clean["dob"] = None
    if clean["dob"] is None:
        add("warn", "dob_unavailable", "age cannot be computed")

    enrolled, flown = clean["enrollment_date"], clean["last_flight_date"]
    if enrolled and flown and flown < enrolled:
        add("warn", "flight_before_enrollment", f"{flown} < {enrolled}")

    country = (clean.get("country") or "").upper()
    if country not in COUNTRY_ALIASES:
        add("reject", "unknown_country", country or "(blank)")
    else:
        if country != COUNTRY_ALIASES[country]:
            add("warn", "country_standardised", f"{country} -> {COUNTRY_ALIASES[country]}")
        clean["country"] = COUNTRY_ALIASES[country]

    if clean.get("tier_code") and clean["tier_code"] not in TIERS:
        add("warn", "unknown_tier", clean["tier_code"])
    if clean.get("is_active") not in (None, "A", "I"):
        add("warn", "unknown_active_flag", clean["is_active"])
    if clean.get("post_code") and not clean["post_code"].isdigit():
        add("warn", "invalid_post_code", clean["post_code"])
        clean["post_code"] = None

    rejected = any(severity == "reject" for severity, _, _ in issues)
    return (None if rejected else clean), issues
