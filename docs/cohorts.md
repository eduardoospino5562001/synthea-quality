# Observations and cohorts

[README](../README.md) · [Observation values](#observation-values) · [Medications in a cohort](#medications-in-a-cohort) · [Indexed cohort](#indexed-cohort)

## Observation values

`synthea-observations` describes the numeric values of `observations.csv` among the patients
alive at the end of the simulation: for each code, n, minimum, the 5th, 25th, 50th, 75th and
95th percentiles and maximum, with their units, in total and by age band and sex. It states
no verdict.

```bash
.venv/bin/synthea-observations /path/to/synthea/output/csv \
    --observation 8480-6 --observation "Diastolic=8462-4" \
    --output-dir ./reports
.venv/bin/synthea-observations /path/to/synthea/output/csv \
    --module examples/hypertension.json --output-dir ./reports
```

It writes `synthea_observations.md` and `synthea_observations.json`, and exits `0` when the
report is written and `2` when it cannot be completed. Without any observation it still
writes the general table: every numeric code and unit among the alive, by patients with a
value, and the codes that need care (see below). Options: `--lookback-years N`, `--top N`,
`--age-bands`, and `--reference-date` or `--metadata`.

### Definitions

| | |
| --- | --- |
| Population | the patients alive at the end of the simulation, or those of a cohort |
| One value per patient | the **latest** with `DATE` on or before the reference date, per code and units; the median of the values sharing that latest `DATE`, if several |
| Used rows | `TYPE` `numeric` and a `VALUE` that is a finite number |
| Units | each `UNITS` is its own group; values are **never converted** |
| Percentiles | linear interpolation between the closest ranks (type 7, the default of R, NumPy and pandas) |
| Small groups | with fewer than **10** patients (`MIN_PATIENTS_FOR_PERCENTILES`), only n, minimum, median and maximum; the 5th, 25th, 75th and 95th percentiles are shown as "—" with a note |
| Lookback | optional: a patient whose latest value is older than N years is left out and counted |

- **Why the latest value per patient.** A patient measured every month would otherwise weigh
  twelve times as much as one measured once a year, and the patients measured most often are
  usually the sickest. One value per patient describes the population, as prevalence does.
  Each group reports how old those values are (median days before the reference date, and
  how many are more than 1 and 3 years old); `lookback_years` or `--lookback-years` leaves
  the old ones out.
- **Left out and counted**, per code: rows of deceased patients or of patients not in
  `patients.csv`, rows with an unusable `DATE` or after the reference date, rows whose `TYPE`
  is not `numeric` (Synthea writes `text` for coded answers) and rows whose `VALUE` is not a
  number. Nothing is dropped silently.
- **Codes that need care.** The general table lists, over the whole table, every code whose
  numeric rows use more than one unit and every code written with more than one `TYPE`.

### Module file keys

```json
{
  "conditions": [{"name": "Hypertension", "codes": ["59621000"]}],
  "observations": [
    {"name": "Systolic blood pressure", "code": "8480-6",
     "reference_range": {"low": 100, "high": 139, "units": "mm[Hg]",
                         "basis": "synthea-configuration",
                         "source": "Synthea configuration (biometrics.yml, blood_pressure.normal)"}},
    {"name": "Systolic blood pressure, patients with hypertension", "code": "8480-6",
     "cohort": {"condition": "Hypertension", "rule": "point"}, "lookback_years": 3}
  ]
}
```

- `code` is a code of `observations.csv`, selected by `CODE` alone. When the table has the
  optional `SYSTEM` column and a code appears under more than one system, its values are
  described together and a note gives the rows of each system.
- `cohort` names a condition of the same file. The rule is `point` by default: the condition
  is active at the reference date. It can also be `lifetime`: a record on or before that
  date. The cohort is exactly the numerator of that condition's prevalence.
- `reference_range` needs `units` and at least one of `low` and `high`. It is compared only
  with values in the same units, and the report shows how many patients fall below, within
  and above it — never a verdict. `basis` says what the range is. `synthea-configuration`
  marks the generator's own settings, and the report adds a note: the comparison shows how
  the output relates to those settings, not whether the values are clinically plausible.
  `external` marks a published or clinical reference.

### Example (official sample)

`examples/hypertension.json` on the official sample (99 alive, 17 with hypertension active at
2026-08-17, an approximate reference date). Blood pressure is written for every alive
patient, always in `mm[Hg]`:

| Observation | Population | Patients | Median | P25–P75 | Below / within / above the configured range |
| --- | --- | ---: | ---: | ---: | ---: |
| Systolic (`8480-6`) | alive | 99 | 120 | 109–130 | 13 / 78 / 8 (100–139) |
| Diastolic (`8462-4`) | alive | 99 | 80 | 72.5–86 | 13 / 73 / 13 (70–89) |
| Systolic | hypertension | 17 | 114 | 105–130 | — |
| Diastolic | hypertension | 17 | 85 | 79–90 | — |

The configured ranges are the baseline Synthea draws from (`BloodPressureValueGenerator`);
medication, lifestyle and a 12-hour variation are added afterwards, so values outside them
are expected. Over the whole table, five codes are written in more than one unit — for
example `788-0` in `fL` and `%`, `33914-3` in `mL/min` and `mL/min/{1.73_m2}`, `89579-7` in
`pg/mL` and `ng/L` — and seven codes with both `TYPE` `numeric` and `text` (urine test
strips such as `2514-8`).

### Validation

The integration suite re-implements the rules with the `csv` module, `datetime` and `math`
only, and checks that every statistic of systolic and diastolic blood pressure — among the
alive and among the patients with hypertension, in total, by sex and by age band — the
range counts, the row accounting, the codes with several units or types and every row of
the general table match exactly. It also checks that `synthea-validate-module` reports the
same observations, key for key.

## Medications in a cohort

`synthea-validate-module` measures the medications a module file lists: among the alive
patients with a condition of the same file (a cohort), or among every alive patient, the
share with each medication. It states no verdict.

```json
{
  "conditions": [{"name": "Hypertension", "codes": ["59621000"]}],
  "medications": [
    {"name": "Lisinopril", "codes": ["314076"],
     "cohort": {"condition": "Hypertension", "rule": "point"},
     "expected": {"active": 0.8, "source": "cited reference"}}
  ]
}
```

| | |
| --- | --- |
| Population | the cohort (`point`, the default: the condition is active at the reference date; or `lifetime`), which is exactly the numerator of that condition's prevalence; without `cohort`, every alive patient |
| Active | patients with a record of any of the codes whose `START` is on or before the reference date and whose `STOP` is empty or after it, by calendar day |
| Ever | patients with a record whose `START` is on or before the reference date |
| Interval | 95% Wilson score interval, as for prevalence |
| Condition as reason | of those patients, how many have such a record whose `REASONCODE` is one of the cohort condition's codes |
| Expected | optional `active` and `ever` proportions with a `source`; shown inside or outside the 95% CI in the table of reference values |

- `codes` are codes of `medications.csv`, which has no `SYSTEM` column (Synthea writes
  RxNorm). A patient counts once per medication, whichever of its codes they have.
- **Records without `STOP`** count as active: Synthea writes no `STOP` for a chronic
  prescription that is never ended. Every medication reports how many of its records have
  none.
- **A code absent from `medications.csv`** (any patient, any date) gets a note: its 0 says
  the code is not in the data, not that the cohort goes without it.
- Rows of patients outside the alive cohort, with an unusable `START`, or starting after the
  reference date are left out and counted; an unparseable `STOP` keeps a row for *ever* and
  leaves it out of *active*.

On the official sample, `examples/hypertension.json` lists the four medications that
`medications/hypertension_medication.json` prescribes, among the 17 alive patients with
hypertension active at 2026-08-17 (an approximate reference date):

| Medication | Active | Ever | Condition as reason |
| --- | ---: | ---: | ---: |
| Lisinopril (`314076`) | 14 (82.35%, 58.97–93.81%) | 14 | 14 |
| Hydrochlorothiazide (`310798`) | 11 (64.71%, 41.30–82.69%) | 11 | 11 |
| Amlodipine (`308136`) | 5 (29.41%, 13.28–53.13%) | 5 | 5 |
| Losartan (`979485`) | 0 (0.00%, 0.00–18.43%) | 0 | 0 |
| Any of the four | 17 (100.00%, 81.57–100.00%) | 17 | 17 |

Losartan never appears in the sample's `medications.csv`: the module prescribes it only to
patients with a lisinopril allergy.

The integration suite recounts the cohort, both shares, their Wilson intervals, the reasons
and the records without `STOP` with the `csv` module and `datetime` only, and checks that
the cohort is, key for key, the numerator `synthea-prevalence` reports for hypertension
with the same file.

## Indexed cohort

An indexed cohort follows every patient with a condition from the patient's first record of
that condition and measures what happens to them afterwards; it is declared in the same
module file as the conditions, the observations and the medications.

```json
{
  "conditions": [{"name": "COVID-19", "codes": ["840539006"]}],
  "index": {"condition": "COVID-19"},
  "outcomes": [
    {"name": "Hospital admission", "type": "event", "table": "encounters", "codes": ["1505002"]},
    {"name": "ICU admission", "type": "event", "table": "encounters", "codes": ["305351004"]},
    {"name": "Ventilated", "type": "event", "table": "devices", "codes": ["449071006"]},
    {"name": "Death", "type": "death"}
  ],
  "by": [{"outcome": "Death", "by": "ICU admission"}]
}
```

- `index.condition` names a condition of the same file.
- Each outcome has a `name`, unique in the file, and a `type`:
  - `event`: `table` is one of `conditions`, `encounters`, `procedures`, `medications`,
    `careplans`, `devices`, `immunizations` and `observations`; `codes` is a non-empty list
    of codes of that table. An event of several tables uses `match`; an event of one table
    keeps `table` and `codes`, with or without filters: see "Outcomes from more than one
    table".
  - `value`: `code` is a code of `observations.csv`; `pick` is `first` (the default) or
    `last`; optional `groups` joins several exact `VALUE` texts under one label.
  - `death`: optional `cause_values`, a list of exact texts of the `VALUE` of observation
    `69453-9`. In the CSV that column holds the description, not the code.
- `window` is optional, per outcome: `{"from_days": 0, "to_days": null}`, in days from the
  index date. The default is day 0 with no end.
- `by` is optional: a non-empty list of `{"outcome": X, "by": Y}`. It crosses the outcome
  X with the outcome Y.

The decisions the section takes:

- The cohort holds alive and deceased patients, each counted once however many records
  they have.
- A patient's index date is the earliest `START` of the index condition on or before the
  reference date.
- Age is completed years at the index date, not at the reference date.
- A `value` outcome takes each patient's earliest (`first`) or latest (`last`) date with a
  non-empty `VALUE` in the window; a patient with several values on that date counts under
  each of them.
- Records of the index condition after the reference date, with an unusable `START` or of a
  patient absent from `patients.csv` are left out and counted in the report; so are, per
  outcome, the records after the reference date, with an unusable date or outside the
  window.
- A missing table leaves only its outcome `SKIPPED`, with the reason; so does an
  `observations.csv` without `VALUE` for a `value` outcome or a `death` with
  `cause_values`. The other outcomes are still measured.
- Without `index`, the report is the same as before.

### Groups of values

A `value` outcome can join several `VALUE` texts under one label, so that a patient with
two rows of the same day counts once instead of twice:

```json
{"name": "Stage group", "type": "value", "code": "21908-9", "pick": "first",
 "groups": {
   "Stage 1": ["Stage 1 (qualifier value)", "Stage 1A (qualifier value)"],
   "Stage 2": ["Stage 2 (qualifier value)", "Stage 2A (qualifier value)"]}}
```

- `groups` is optional and only a `value` outcome may have it. Its keys are the labels and
  its values are non-empty lists of exact `VALUE` texts.
- A text that belongs to a group counts under the label of the group; a text outside every
  group keeps its own text.
- A patient whose values of the picked date fall all in the same group counts **once**;
  the number of patients with several values is counted after the grouping.
- The label `no value` is reserved: it is the stratum of the patients without a value.
- The file is rejected when `groups` is not an object or is empty, when a label is empty,
  repeats another label once trimmed or is a text of another group (a label that is a
  text of its own group is allowed), when a list is empty or holds an empty text, when a
  text is repeated inside a group or belongs to two groups.

### Crossing one outcome with another

`by` measures an outcome X inside the strata of another outcome Y:

- X can be of any type; Y has to be a `value` or an `event`, because a `death` has no
  strata to give.
- A `value` Y gives one stratum per value, in the order of the table of values, and a last
  one for the patients of the cohort without a value.
- A `value` Y with a value whose text is exactly `no value` gives no crossing: that text
  is already the label of the patients without a value, so the crossing is left out with
  its reason. Put the text in a group with another label to count it.
- An `event` Y gives two strata: with the event and without it.
- The denominator of a stratum is the cohort of the stratum and the numerator the patients
  of X inside it, with its 95% CI. A patient with several values of Y counts in each of
  them, so the denominators may add up to more than the cohort; the report says how many
  patients are under more than one stratum.
- When X is a `death` with `cause_values`, each stratum also counts the deaths with that
  cause.
- **The crossing does not require Y to be observed before X**: each outcome keeps its own
  window, and the report says so under the table.
- The file is rejected when `by` has no `index`, is not a non-empty list, has an unknown
  key, names an outcome the file does not define, crosses an outcome with itself, uses a
  `death` to give the strata, or repeats the same pair.

The Markdown of a crossing is a section of its own with the table
`| <Y> | Cohort | <X> (95% CI) |`, plus the column `| With the cause |` when X is a death
with a cause. The JSON keeps them in `indexed_cohort.crosses`, one element per crossing,
with its strata and the patients under more than one of them.

### Example (official sample)

`examples/covid19.json` on the official sample with the reference date 2026-08-17: 4
patients (2 F, 2 M), one of them admitted to hospital on the index date.

| Outcome | Type | Window | Patients (95% CI) |
| --- | --- | --- | ---: |
| Hospital admission | event | day 0 onward | 1 (25.00%; 4.56–69.94%) |
| ICU admission | event | day 0 onward | 0 (0.00%; 0.00–48.99%) |
| Ventilated | event | day 0 onward | 0 (0.00%; 0.00–48.99%) |
| Death | death | day 0 onward | 0 (0.00%; 0.00–48.99%) |
| Recovered | event | day 0 onward | 1 (25.00%; 4.56–69.94%) |
| COVID-19 ended | event | day 0 onward | 4 (100.00%; 51.01–100.00%) |

The crossing of the same file measures the deaths inside the ICU admissions:

| ICU admission | Cohort | Death (95% CI) |
| --- | ---: | ---: |
| with ICU admission | 0 | 0 (—) |
| without ICU admission | 4 | 0 (0.00%; 0.00–48.99%) |

The integration suite recounts the cohort and every outcome with the `csv` module only.

### Outcomes from more than one table

An event outcome can be made of several parts, each with its own table and its own
codes, and it can filter the records it accepts. The case that needs it is the end of
a COVID-19 isolation: it is either the care plan that ends, or a negative test — two
tables that say the same thing in different words.

```json
{"name": "Recovered", "type": "event", "op": "any",
 "match": [
   {"name": "Isolation ended", "table": "careplans", "codes": ["736376001"],
    "reasons": ["840539006"], "at": "stop"},
   {"name": "Negative test", "table": "observations", "codes": ["94531-1"],
    "values": ["Not detected (qualifier value)"]}]}
```

There are two forms, and an event uses only one of them:

- an event of one table: `table` and `codes`, with the filters below;
- an event of several parts: `match`, a list of at least two parts, each with its own
  `table` and `codes` and its own filters. `op` says how they combine: `any` (the
  default) counts a patient with one part, `all` needs every part.

The filters narrow the records a part accepts:

| Filter | Column | Tables that have it |
| --- | --- | --- |
| `values` | `VALUE` | `observations` |
| `reasons` | `REASONCODE` | `encounters`, `procedures`, `medications`, `careplans` |
| `at` | `STOP` | `conditions`, `encounters`, `procedures`, `medications`, `careplans`, `devices` |

- `values` and `reasons` are non-empty lists of exact texts, compared as they are
  written in the CSV.
- `at` is `start` (the default) or `stop`: with `stop` the record counts on the date of
  its `STOP`, and a record without a `STOP` is still open and does not count.
- The three filters work the same in an event of one table and in a part of a `match`.

Every record of a part goes through six steps, in this order, and a record left out is
counted in exactly one of them. `rows_matched` is the total of the records of the codes
of the part, of the patients of the cohort; each of the five counters of the steps
below counts the records that its own step leaves out:

| # | Step | Counter |
| --- | --- | --- |
| 1 | the code, of a patient of the cohort | `rows_matched` |
| 2 | `values` / `reasons` | `rows_filtered_out` |
| 3 | with `at: stop`, a record without a `STOP` | `rows_not_ended` |
| 4 | an empty or unparseable date | `rows_date_unusable` |
| 5 | a date after the reference date | `rows_after_reference` |
| 6 | a date outside the window | `rows_outside_window` |

The date of a part is the first of its records inside the window. The date of the
outcome is the earliest of its parts with `any` (the day the patient has one of them)
and the latest with `all` (the day the patient has the last of them). The days to the
outcome are those days, one per patient.

The JSON of an event gains four keys: `op`, how the parts combine; `matches`, one
element per part with its rule (`name`, `table`, `codes`, `values`, `reasons`, `at`),
the patients it found and its own `rows_*` counters; and the two counters
`rows_filtered_out` and `rows_not_ended`, the records the filters and the open records
of the parts leave out. The other `rows_*` of the event are the sum of the counters of
its parts. An event of several parts has no table of its own and no codes: its `table`
is `null` and its `codes` is `[]`.

The Markdown of an event of one table without filters is the same as before. An event
of several parts, or with a filter, says how its parts combine, adds the table

| Part | Table | Codes | Filter | Patients |

with one row per part, and names the days to the outcome; an event of one table without
filters keeps the days to its first record. The `Filter` column says `VALUE is …`,
`REASONCODE is …` and `on STOP`, separated by `; `, or `—` when the part filters on
nothing. The line of the records left out adds the records the filters and the open
records of the parts.

A table that is not in the dataset, or a table without the column that a part needs
(`VALUE`, `REASONCODE` or `STOP`), leaves only that outcome `SKIPPED` with the reason;
the other outcomes are still measured.

The file is rejected when a `match` is used with `table`, `codes`, `values`, `reasons`
or `at`; when `op` is used without a `match` or is neither `any` nor `all`; when the
`match` is not a list or has less than two parts; when a part is not an object, has an
unknown key, a table the tool does not know, an empty `codes` list or an empty `name`;
when a part repeats the name of another part or the default name of another part; when
two parts say the same thing; when `values` or `reasons` is null, is not a non-empty list
of non-empty texts or repeats a text; when `values` is used with a table that has no
`VALUE`, or `reasons` with a table that has no `REASONCODE`; when `at` is neither
`start` nor `stop`, or `at: stop` is used with a table that has no `STOP`; and when an
event of one table uses a filter its own table does not have.

### Not covered yet

Windows anchored to another outcome, second episodes, daily series, crossing more than
one outcome at a time, and survival estimates (Kaplan-Meier).
