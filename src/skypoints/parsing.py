"""Readers that turn each source format into the same canonical record shape."""
import re
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

FIELDS = ("member_name", "member_id", "enrollment_date", "last_flight_date", "tier_code",
          "agent_name", "state", "country", "post_code", "dob", "is_active", "member_type")

PIPE_HEADERS = {
    "member_name": "member_name", "member_id": "member_id", "enrollment_date": "enrollment_date",
    "last_flight_date": "last_flight_date", "tier_code": "tier_code", "agent_name": "agent_name",
    "state": "state", "country": "country", "post_code": "post_code", "dob": "dob",
    "is_active": "is_active",
}

EXCEL_HEADERS = {
    "id": "member_id", "unique id": "member_id", "name": "member_name",
    "member name": "member_name", "tiercode": "tier_code", "tier type": "tier_code",
    "dob": "dob", "date of birth": "dob", "enrollmentdate": "enrollment_date",
    "date of enrollment": "enrollment_date", "flightdate": "last_flight_date",
    "flight date": "last_flight_date", "date of flight": "last_flight_date",
    "individual or corporate": "member_type",
}

FEED_NAME = re.compile(r"_(\d{8})_(\d{6})\.\w+$")


def parse_date(value, fmt):
    """Return (date or None, error or None). Blank and 'NULL' mean missing, not invalid."""
    if isinstance(value, datetime):
        return value.date(), None
    if isinstance(value, date):
        return value, None
    text = "" if value is None else str(value).strip()
    if text.upper() in ("", "NULL"):
        return None, None
    if isinstance(value, int):
        text = text.zfill(8)  # numeric cells lose the leading zero of MMDDYYYY
    if "-" in text:
        fmt = "%Y-%m-%d"
    elif not re.fullmatch(r"\d{8}", text):
        return None, f"invalid date '{text}'"
    try:
        return datetime.strptime(text, fmt).date(), None
    except ValueError:
        return None, f"invalid date '{text}'"


def feed_timestamp(path):
    match = FEED_NAME.search(Path(path).name)
    if not match:
        raise ValueError(f"file name must end _YYYYMMDD_HHMMSS.<ext>: {Path(path).name}")
    return datetime.strptime("".join(match.groups()), "%Y%m%d%H%M%S")


def read_pipe(path):
    """Yield (line_no, record, structural_error). Columns are mapped by header name."""
    with open(path, encoding="utf-8-sig") as handle:
        header = None
        for line_no, line in enumerate(handle, 1):
            line = line.rstrip("\r\n")
            if not line.strip():
                continue
            parts = line.split("|")[1:]
            kind, values = parts[0] if parts else "", parts[1:]
            if kind == "H" and header is None:
                header = [PIPE_HEADERS.get(v.strip().lower()) for v in values]
                if None in header:
                    raise ValueError(f"unknown column in header: {line}")
            elif kind == "D" and header is not None:
                if len(values) != len(header):
                    yield line_no, {"raw": line}, f"expected {len(header)} columns, got {len(values)}"
                else:
                    record = dict.fromkeys(FIELDS)
                    record.update({k: v.strip() or None for k, v in zip(header, values)})
                    record["raw"] = line
                    yield line_no, record, None
            else:
                yield line_no, {"raw": line}, "unexpected record type or missing header"
        if header is None:
            raise ValueError("file has no header record")


def read_excel(path, country):
    """Legacy per-country extracts. Their IDs are only unique within one country."""
    rows = load_workbook(path, read_only=True, data_only=True).active.iter_rows(values_only=True)
    header = [EXCEL_HEADERS[str(h).strip().lower()] for h in next(rows)]
    for line_no, values in enumerate(rows, 2):
        if all(v is None for v in values):
            continue
        record = dict.fromkeys(FIELDS)
        record.update(zip(header, values))
        record["raw"] = repr(values)
        if record["member_id"] is not None:
            record["member_id"] = f"{country}-{record['member_id']}"
        record["country"] = country
        yield line_no, record, None
