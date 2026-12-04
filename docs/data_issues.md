# Data issues and assumptions

| # | Observation | Handling |
|---|---|---|
| 1 | Spec marks Member Name as key column, Member ID not | Names are not unique; Member ID is the key |
| 2 | Layout lists Post Code; sample header and rows omit it | Local parser maps by header; Snowflake expects the 10-column sample |
| 3 | DOB `03051985` can be 5 March or 3 May; other dates are YYYYMMDD | Assumed MMDDYYYY, flagged `ambiguous_dob` |
| 4 | Sample staging table shows DOB `3051985` (leading zero lost) | Keep raw as text; type as DATE |
| 5 | Sample staging rows 2-5 have no Agent Name, shifting columns; `County` for Country | Column-count and country checks |
| 6 | Country codes mix `AU`, `PHIL`, `IND`, `USA`, `CAN` | Reference mapping to one code |
| 7 | Member IDs of 4, 5 and 6 digits | Accepted (VARCHAR(18)); confirm with source |
| 8 | AUS: DOB is the text `NULL` | Loaded as null, warned |
| 9 | AUS: enrollment date `2021-13-13` | Row rejected (mandatory field) |
| 10 | USA: no DOB column | Age null, warned |
| 11 | USA: dates are integers such as `1052022` | Zero-padded, read as MMDDYYYY |
| 12 | Excel IDs restart at 1 in each country | Prefixed (`IND-1`); moves between these files cannot be detected |
| 13 | Three headers differ for the same fields; only IND has Individual/Corporate | Header mapping; `member_type` kept locally |
| 14 | Email names `USA.csv`, `IND.csv`; files received are `.xlsx` | Excel reader used |
| 15 | "Mike" appears in AUS and USA | Not merged: a name is not an identity |

"Latest record" means newest feed file timestamp, then latest flight date, enrollment date, line.
