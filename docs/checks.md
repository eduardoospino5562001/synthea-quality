# CSV quality checks

[README](../README.md) · [What it is](#what-it-is) · [Installation](#installation) · [Quick start](#quick-start) · [Interpreting the statuses](#interpreting-the-statuses) · [Severities](#severities) · [Schema compatibility](#schema-compatibility) · [Checks implemented](#checks-implemented) · [Documented relations not applied](#documented-relations-not-applied) · [Reports](#reports) · [Exit codes](#exit-codes)

## What it is

| | |
| --- | --- |
| Input | a directory of Synthea **CSV** export files (`patients.csv`, `encounters.csv`, …) |
| Output | one Markdown report for a person and one JSON report for automation |
| Basis | a versioned schema contract plus rules confirmed from Synthea's documentation and source code |
| Nature | deterministic checks: a failure is always a reproducible fact about the data |
| Not | a statistical validator, a FHIR validator, or a generator of synthetic data |

## Installation

Requirements: **Python 3.11 or newer**; the only runtime dependency is **pandas**.

```bash
git clone https://github.com/eduardoospino5562001/synthea-quality.git && cd synthea-quality
uv venv --python 3.11
uv pip install -e ".[dev]"
```

Equivalent without `uv`:

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e ".[dev]"
```

Verify the install:

```bash
.venv/bin/synthea-quality --version
.venv/bin/python -m synthea_quality --version
.venv/bin/pytest -m "not integration"
```

## Quick start

```bash
.venv/bin/synthea-quality /path/to/synthea/output/csv --output-dir ./reports
```

```
synthea-quality 0.15.1

Dataset:  /path/to/synthea/output/csv
Tables:   18 of 19 described by the contract (missing: patient_expenses)
Contract: COMPATIBLE
          18 of the 19 contract tables were observed; every observed table matches contract 'synthea-csv-2026-08'
Checks:   155 total - 143 PASS, 6 WARNING, 0 FAIL, 3 NOT_APPLICABLE, 3 SKIPPED, 0 ERROR

Warnings: 6 (legitimate Synthea data worth a look; the report lists them with their metrics)

Reports:
  /…/reports/synthea_quality_report.md
  /…/reports/synthea_quality_report.json
```

The output directory is created if it does not exist and defaults to the current
directory. The file names are fixed. The dataset is read only: the tool never writes
inside it.

## Interpreting the statuses

| Status | Meaning |
| --- | --- |
| `PASS` | the dataset satisfies the check |
| `WARNING` | worth a human look, but legitimate Synthea data: a repeated row, a column the exporter never fills, an event dated before birth |
| `FAIL` | a deterministic violation of a confirmed rule: a null or duplicate primary key, an orphan foreign key, an interval that ends before it starts, a death before a birth, a value that matches no documented date format, a row whose field count does not match the header |
| `NOT_APPLICABLE` | there was nothing to check: no value at all in the column, or no row with both dates to compare |
| `SKIPPED` | the check could not be run: the table is absent, the column does not exist in this dataset's schema, or the file could not be read. The message always says why |
| `ERROR` | the tool itself could not complete the check — never a defect of the data |

`SKIPPED` and `NOT_APPLICABLE` are not passes. They state what was **not** established,
which is what makes a report about a partial dataset readable.

## Severities

Severity describes the **impact a check would have if it failed**. It is a property of the
check, not of the observed outcome, and it is not a measure of how alarming a finding is.

| Severity | What a failure would mean | Examples |
| --- | --- | --- |
| `HIGH` | the relational contract or a whole table's meaning is broken | null or duplicate primary key, orphan foreign key |
| `MEDIUM` | one row cannot be interpreted | interval ending before it starts, death before birth, a value matching no documented date format, exact duplicate rows |
| `LOW` | informative; the data is not corrupted | null counts, a column that is empty for every row |

## Schema compatibility

Every dataset is compared with a **versioned schema contract** (`synthea-csv-2026-08`
today): the 19 tables Synthea can write and the exact header of each one, extracted
mechanically from `CSVConstants.java` rather than typed by hand.

The contract also recognizes one extension to `observations.csv`. A single
`SYSTEM` column may appear between `CATEGORY` and `CODE`. The contract summary
identifies this variant. All original columns must remain in order, and row
width checks use the actual header. Other additions, omissions, duplicates
and reordered columns remain incompatible.

| Result | Meaning |
| --- | --- |
| `COMPATIBLE` | every observed table matches the contract. This is evidence of consistency, **not proof** of the dataset's version: tables the dataset does not contain were never compared |
| `INCOMPATIBLE` | at least one observed table deviates — a missing, unrecognized, duplicated or misplaced column. That is positive evidence of a different schema |
| `UNKNOWN` | no known table was observed, so there is nothing to compare |

A missing table never makes a dataset incompatible: Synthea legitimately omits files
(`patient_expenses.csv` is excluded by default), so the report states the real scope —
"18 of the 19 contract tables were observed" — instead of implying more.

## Checks implemented

155 checks on the current official sample, in five families:

| Family | Count | What it checks |
| --- | --- | --- |
| Structure | per table, reported only when broken | every data row's field count against the header, with the CSV reader, before any check loads the table. A table that fails is reported as one `FAIL` and none of its other checks may report `PASS` |
| Schema | per table | the header against the contract, reported in its own section rather than as individual checks |
| Primary keys | 8 | the columns the data dictionary marks as unique; nulls and duplicates are reported as distinct defects |
| Foreign keys | 42 | documented references resolve to the parent table, over non-null values only |
| Data quality | 86 | exact duplicate rows (19), columns empty for every row (19), null counts per table (19), date formats of 29 confirmed date columns |
| Temporal | 19 | `START <= STOP` (7 tables), `BIRTHDATE <= DEATHDATE` (1), events dated before birth (11) |

A well-formed dataset gets no structure check at all: the validation only speaks when a
row does not line up with the header, so a clean run keeps exactly the numbers above.

Rules are confirmed before they are coded: the data dictionary, the generator source
(`CSVExporter.java`) and a measurement on the reference sample have to agree. Two
consequences:

- `imaging_studies.Id` is **not** treated as a primary key: the dictionary documents it as
  a non-unique identifier and the sample repeats it as expected (65 of 478 rows);
- no rule comes from a column name alone. A rule naming a table or column that does not
  exist fails at import time, not at run time.

## Documented relations not applied

The report has its own section for relationships Synthea's documentation describes that
this tool does **not** apply as constraints. They are **not** dataset defects and **not**
findings about the dataset being reported. Each entry carries what the documentation says,
what the generator code does, evidence measured on the *reference* dataset, why it is not
enforced, and what remains uncertain about its semantics.

| Relation | Why it is not enforced |
| --- | --- |
| `claims_transactions.PATIENTINSURANCEID` → `payer_transitions.MEMBERID` | the exporter writes the claim's plan record member id but exports only the plans that ended on or after 1970-01-01; on the reference sample 170 of 79,453 references match no `MEMBERID`, all dated before 1970: 149 belong to a patient with no `payer_transitions` row and 21 to two patients whose rows start in 1969 (reported as synthetichealth/synthea#1725) |
| `claims_transactions.FROMDATE <= TODATE` | 6,555 of 85,047 rows of the reference sample carry `1970-01-01T00:00:00Z` in `TODATE`, a value that may correspond to a stop time that was never set, so the inversion may mean "no end" rather than an error; its semantics are still pending confirmation |
| `payer_transitions.START_DATE <= END_DATE` | clean on the reference sample, but its end date goes through the same possibly-unset timestamp path, so an open-ended plan could invert it |

Those quantities are always attributed to the dataset they came from — the official
2026-08 sample, named in the report — and never presented as if they had been measured on
the dataset being reported.

## Reports

| Output | Audience | Contents |
| --- | --- | --- |
| `synthea_quality_report.md` | a person | one-line verdict, scope and contract result, counts, findings (`FAIL` and `WARNING`) with metrics and samples, detail by category, what was deliberately not checked, table inventory |
| `synthea_quality_report.json` | automation | the same information, structured and versioned (`schema_version`), with every metric and sample of every check |

An excerpt of the Markdown:

```markdown
# Synthea dataset quality report

Verdict: no check failed; **6 warning(s)** are worth a look.

## Scope and schema compatibility
- Tables observed: **18** of the 19 the contract describes.
- Contract result: **COMPATIBLE**
  - 18 of the 19 contract tables were observed; every observed table matches contract 'synthea-csv-2026-08'

A `COMPATIBLE` result means every **observed** table matches this contract. It is evidence
of consistency, not proof that the dataset was produced by one exact Synthea version:
tables the dataset does not contain were never compared.

## Summary
| Status | Checks |
| --- | ---: |
| `PASS` | 143 |
| `WARNING` | 6 |
| `FAIL` | 0 |
| **total** | **155** |

## Findings

### `WARNING` — `duplicates.observations` (MEDIUM)

36 row(s) of observations belong to 18 repeated row value(s) (18 redundant row(s))

Metrics: rows=68648, duplicated_rows=36, duplicate_groups=18, redundant_rows=18, sample_limit=5

Samples:
- row=`7233` values: DATE=`2024-01-07T15:52:37Z`, PATIENT=`3c0e60c4-…`, CODE=`2744-1`, …
```

The same information in JSON:

```json
{
  "schema_version": 1,
  "dataset": {
    "tool_version": "0.15.1",
    "generated_at": "2026-09-12T15:46:37+00:00",
    "schema_contract": "synthea-csv-2026-08",
    "contract_tables": 19,
    "contract_status": "COMPATIBLE",
    "tables_observed": 18,
    "missing_known_tables": ["patient_expenses"],
    "load_errors": [],
    "unresolved_relations": []
  },
  "summary": {
    "checks_total": 155,
    "by_status": {"PASS": 143, "WARNING": 6, "FAIL": 0, "NOT_APPLICABLE": 3, "SKIPPED": 3, "ERROR": 0},
    "by_category": {"schema": 0, "primary_keys": 8, "foreign_keys": 42, "data_quality": 86, "temporal": 19, "other": 0},
    "findings_by_severity": {"HIGH": 0, "MEDIUM": 2, "LOW": 4},
    "highest_severity_finding": "MEDIUM",
    "has_failures": false
  }
}
```

(`unresolved_relations` is shown empty here only to keep the example short; a real report
lists the three relations above.) The JSON contains no Markdown and no report inside a
report: it is the structured truth the Markdown is rendered from.

## Exit codes

| Code | Meaning |
| --- | --- |
| `0` | the run completed and no check failed |
| `1` | the run completed but at least one check failed: a data defect |
| `2` | the tool could not complete the run: the directory holds no table the tool knows, a table could not be read at all, a report could not be written, or a check errored |

Warnings alone never change the exit code. An unreadable table does, because the analysis
is then incomplete: the terminal summary names it, the report records it under
`load_errors`, and every check of that table is `SKIPPED` rather than passed.

**`0` does not mean `contract_status == COMPATIBLE`.** It means that no check which ran
produced a `FAIL` or an `ERROR`. A dataset written by a Synthea version this tool does not
support is reported as `INCOMPATIBLE` — a legitimate version that cannot be checked here,
not a defect of the data — and its run can still exit `0`. An automation that needs
exactly the supported contract must therefore test `contract_status` as well as the exit
code. This is deliberate: no `--strict-schema` exists and the contract result is never
promoted to a defect.

This is **not** a statistical gate: every check is deterministic, no rate is compared
against an expectation, and no tolerance is invented. Usage errors print one readable line
without a traceback; an unexpected failure is reported with its traceback on stderr and
still returns `2`, so a real bug is never swallowed.
