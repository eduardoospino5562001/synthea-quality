# Population analysis

[README](../README.md) · [Dataset profile](#dataset-profile) · [Prevalence](#prevalence) · [Incidence](#incidence)

## Dataset profile

The [CSV quality checks](checks.md) say whether a dataset is broken. `synthea-profile` says what it
**contains**: a descriptive profile of the population, computed from `patients.csv`, and
the most common codes of each clinical table among the patients alive. It
states no verdict — no `PASS`/`FAIL`, no severity, no expected range — and it is a
separate command, so `synthea-quality` keeps its output and exit codes unchanged.

```bash
.venv/bin/synthea-profile /path/to/synthea/output/csv --output-dir ./reports
```

It writes `synthea_profile.md` and `synthea_profile.json` (fixed names) and describes,
following the Synthea maintainer's guidance, the patients **alive at the end of the
simulation** — `DEATHDATE` empty; the deceased are counted but not profiled further:

| Section | Content |
| --- | --- |
| Population | total, alive and deceased patients |
| Age | the alive patients' age at the reference date in bands (`0-4`, `5-17`, `18-44`, `45-64`, `65+` by default; `--age-bands 0,18,65` to change them), median, minimum and maximum |
| Distributions | the alive patients by `GENDER`, `RACE`, `ETHNICITY` and `STATE`, and the top 10 `COUNTY` values (`--top-counties N`), with count and percentage; an empty value is its own row, and a tie split by the top-N cut is noted (ties are broken alphabetically) |
| Date range | earliest and latest `BIRTHDATE` and `DEATHDATE` |
| Empty and unparseable values | per column used, counted rather than dropped |
| Most common codes | one section per clinical table (`conditions`, `medications`, `procedures`, `observations`, `immunizations`, `allergies`, `careplans`): the 20 most frequent codes (`--top N`) by distinct alive patients, with description, percentage of the alive patients and records |

A missing table or column skips only the sections that need it, as `SKIPPED` with the
reason.

### Most common codes

Each clinical table gets a section listing its codes by the number of **distinct alive
patients with at least one record of the code, ever**. That count is historical: it is
not the number of patients in whom a condition is active at the reference date, which is
prevalence and a later step. Every section opens with that reminder.

- **Distinct patients, not rows**: a patient with hundreds of blood-pressure
  observations counts once; `records` is shown next to it for scale.
- **A code is `SYSTEM` + `CODE`** in the tables that have a `SYSTEM` column (conditions,
  procedures, allergies, and observations when it has the optional column). `allergies` mixes SNOMED-CT and RxNorm, so equal numbers from
  two systems are never merged. Elsewhere a code is `CODE`.
- **One description per code, without hiding the others**: the most frequent description
  over the whole table is shown. Codes written with more than one description are counted,
  and up to 10 per table are listed with every variant and its records. The official
  sample has five: two in medications, one in observations and two in immunizations.
- **Deterministic order**: distinct patients, then records, then system and code. A
  top-N cut that falls inside a group with the same number of patients is noted.
- **Nothing is dropped silently**: rows of deceased patients, rows whose `PATIENT` is not
  in `patients.csv` and alive rows without a `CODE` are counted, then left out.
- Each table is read once, only `PATIENT`, `CODE` and (when present) `SYSTEM` and
  `DESCRIPTION`, and released before the next one, so memory follows the largest table.

### The reference date

Ages depend on when the simulation ended, and **the CSV export does not record it**.
Synthea simulates up to `Generator.stop`, which defaults to the moment Synthea ran (`-e
YYYYMMDD` overrides it), and writes that date only to its run metadata file
(`output/metadata/*.json`, key `endTime`), which the official sample does not ship. The
profile resolves it in this order and records the source in both reports:

| Source | How | Recorded as |
| --- | --- | --- |
| `--reference-date YYYY-MM-DD` | a date you choose | `user`, exact |
| `--metadata FILE` | `endTime` of a Synthea metadata file | `synthea_metadata`, exact |
| neither | the latest `START`/`STOP` in `encounters.csv` | `max_encounter_date`, **approximation** |

The two options are mutually exclusive. The approximation can fall on either side of
the real end: every exported encounter starts before it, but one still open when the
simulation ends can stop after it. A metadata `endTime` earlier than the
latest encounter `START` is contradictory — the file may belong to another run — so the
profile uses it as asked and adds a note. A later `STOP` is normal for an encounter still
open when the simulation ends and does not add a note.

The same file may hold `exporter.years_of_history`, which drives the time-filtered
dataset notice (see *The exported history* under *Incidence*): every analysis report
shows it right after its title, and records it as `export_history` in its JSON.

### Example (official sample)

```
synthea-profile (synthea-quality 0.15.1)

Dataset:    /…/csv-latest
Reference:  2026-08-17 (APPROXIMATION, source: max_encounter_date)
Patients:   108 total - 99 alive, 9 deceased
Sections:   16 computed, 0 skipped
```

An excerpt of `synthea_profile.md`:

```markdown
## Reference date

**2026-08-17** — an **approximation**, source `max_encounter_date`.

## Age at the reference date

Alive patients: **99**, with a known age: **99**. Median **36**, minimum **0**, maximum **95** years.

| Age band | Patients | % |
| --- | ---: | ---: |
| 0-4 | 4 | 4.04 |
| 5-17 | 17 | 17.17 |
| 18-44 | 40 | 40.40 |
| 45-64 | 28 | 28.28 |
| 65+ | 10 | 10.10 |

## Conditions: most common codes

> Patients are alive patients with at least one record of the code ever (historical), not patients in whom it is active at the reference date; that distinction belongs to prevalence.

Alive patients: **99**, with at least one record: **99**. Rows: 3517 (3199 of alive patients). Distinct codes: 186 in the table, 174 among the alive; the 20 most frequent are listed.

| # | SYSTEM | CODE | DESCRIPTION | Patients | % alive | Records |
| ---: | --- | --- | --- | ---: | ---: | ---: |
| 1 | `http://snomed.info/sct` | `314529007` | Medication review due (situation) | 99 | 100.00 | 640 |
| 2 | `http://snomed.info/sct` | `66383009` | Gingivitis (disorder) | 78 | 78.79 | 224 |
| 3 | `http://snomed.info/sct` | `160903007` | Full-time employment (finding) | 77 | 77.78 | 223 |
```

The JSON carries `schema_version` (its own, independent of the quality report's),
`tool_version`, `generated_at`, `data_dir`, the reference date with `source`,
`approximate` and `detail`, the tables read with their row counts, and every section.
Two runs over the same data differ only in `generated_at`.

Exit codes: `0` when the profile was written, whatever was skipped; `2` when it could not
be completed — a usage error, no known table, an unusable reference date or metadata
file, a write failure, or a table the profile needs that is present but unreadable (the
profile is then still written and marked incomplete). There is no `1`: a profile has no
findings.

`synthea_quality.profile.reference` (the reference date and its provenance) and
`synthea_quality.profile.population` (alive patients, ages, age bands) depend on neither
the renderers nor the command line, so later analyses can reuse them.

## Prevalence

`synthea-prevalence` measures how many of the patients **alive at the end of the
simulation** have a condition. It is meant to replace the one-off notebook that validating a
new module usually involves: the definitions are written down, the result carries its
provenance, and anyone can rerun it on the same dataset.

```bash
.venv/bin/synthea-prevalence /path/to/synthea/output/csv \
    --condition "Myocardial infarction=22298006,401303003,401314000;acute" \
    --expected "Myocardial infarction:lifetime=0.03" \
    --output-dir ./reports
```

It writes `synthea_prevalence.md` and `synthea_prevalence.json`. Like the profile, it
describes and never judges, skips with the reason what it cannot compute, and exits `0`
when the report is written and `2` when it cannot be completed.

### Definitions

| Measure | Numerator | Denominator |
| --- | --- | --- |
| Point prevalence | alive patients with a record of the condition whose `START <= ref` and whose `STOP` is empty or `> ref` | alive patients |
| Lifetime prevalence | alive patients with a record whose `START <= ref` | alive patients |

- `ref` is the reference date of the profile (explicit, from Synthea's metadata, or the
  latest encounter as a labelled approximation). `START == ref` is active on that day;
  `STOP == ref` is not.
- A patient counts once per condition, whichever of its codes they have.
- Both measures come in total and, for the conditions asked for, by age band at `ref` and
  by `GENDER`; a stratum's denominator is its own alive patients, and an empty stratum
  keeps its row without a rate.
- Every rate has a **95% Wilson score interval**, which stays inside `[0, 1]` and is
  never empty for small counts.
- Rows of deceased or unknown patients, rows without a code, rows whose `START` cannot be
  placed in time and rows starting after `ref` are counted, then left out. A `STOP` that
  cannot be parsed keeps the row for lifetime prevalence only.
- Every condition shows how many of its records have no `STOP`, out of the records used:
  such a record counts as active at the reference date.
- A condition can be **declared acute** (`;acute`, or `"acute": true` in a file); the tool
  never infers it. When a declared acute condition has records without `STOP`, a note says
  that point prevalence then counts every past event as still active and that lifetime
  prevalence is the meaningful measure.
- When point prevalence is far below lifetime prevalence (at most a tenth of it), a note
  says that point prevalence describes chronic or still-active conditions and that
  lifetime prevalence is the relevant measure for acute events.

### Conditions and reference values

| Option | Example |
| --- | --- |
| `--condition NAME=CODES[;acute]` (repeatable) | `--condition "Myocardial infarction=22298006,401303003,401314000;acute"` |
| `--conditions FILE.json` | `{"conditions": [{"name": "Myocardial infarction", "codes": ["22298006", "401303003", "401314000"], "acute": true, "expected": {"lifetime": 0.03, "source": "CDC 2019"}}]}` |
| `--expected NAME:MEASURE=VALUE` (repeatable) | `--expected "Myocardial infarction:lifetime=0.03"` |

Codes are SNOMED CT unless written `SYSTEM|CODE`. A reference value is shown next to the
observed rate with the difference and whether it lies **inside or outside the observed 95%
CI** — a description, not a verdict.

### The general table and the social codes

Without `--condition` the report still lists **every condition code** among the alive, by
point prevalence (the Markdown shows the top 30, `--top N`; the JSON has all of them).

Synthea writes the answers of its social determinants of health screening (employment,
education, stress, social isolation, violence, housing, transport…) and an administrative
marker (`Medication review due`) as conditions, and on the sample they dominate the list.
They are excluded from the general table **by default** and put back with
`--include-social`; the report says how many codes and records were left out. Conditions
asked for by code are never filtered.

The list is not the SNOMED `(finding)` tag, which would also drop clinical findings such as
prediabetes and obesity and keep `Medication review due (situation)` and `Refugee
(person)`. It is every condition code written by two Synthea modules,
`encounter/sdoh_hrsn.json` (20 codes) and `med_rec.json` (1 code), extracted by
`scripts/extract_social_codes.py` from Synthea commit `d9d07a6e`, versioned as
`synthea-d9d07a6e-social-1`, and recorded in every report with the modules that write each
code. Substance use and anxiety screening findings are clinical and stay in the table.

`--exclude-codes FILE` replaces that list with the codes of the file (UTF-8, with or
without BOM): one code per
line, `#` starting a comment (whole line or trailing), blank lines ignored, and anything
else on the line an error, so a stray column is never silently dropped. The match is by
`CODE` alone, in any `SYSTEM`; repeated codes are kept once and counted, and a file with
no codes is valid and excludes nothing. It cannot be combined with `--include-social`.
The report records the file (`path`, SHA-256, codes listed, duplicates) and lists any
listed code with no record in `conditions.csv`. `examples/social_codes.txt` holds the
built-in list in this format.

### Validation against module-validation

The Synthea project's
[module-validation](https://github.com/synthetichealth/module-validation) notebooks are the
reference point. `MI Module Validation.ipynb` is the one that computes a rate of a
condition over the population, and the integration suite reproduces its logic on the
official sample. The two do not measure the same thing, and the differences are documented
rather than forced away:

| | Notebook | `synthea-prevalence` |
| --- | --- | --- |
| Label | "Synthea MI Incidence Rate" | lifetime (and point) prevalence |
| Codes | every condition whose description contains "myocardial infarction" (on the sample: 3 acute codes and `History of myocardial infarction (situation)`) | the codes given; the notebook's four can be given explicitly |
| Numerator | distinct patients with a matching record, at any date | distinct **alive** patients with a record whose `START <= ref` |
| Denominator | every patient in `patients.csv`, deceased included | alive patients |
| Time | none | the reference date |
| Interval | none | 95% Wilson |
| Official sample | 7 / 108 = **6.48%** | same four codes: 7 / 99 = **7.07%** (95% CI 3.47–13.88%) |

Every myocardial infarction patient of the sample is alive, so the numerators agree and the
rates differ only by the nine deceased patients in the notebook's denominator. On this
sample the acute codes `401303003` (STEMI) and `401314000` (NSTEMI) never have a `STOP`,
so the point prevalence of myocardial infarction equals its lifetime prevalence (6 / 99
with the three acute codes). The generator explains it: `heart/stemi_pathway.json` and
`heart/nsteacs_pathway.json` start those conditions and no module ends them, while
`22298006` is ended by `myocardial_infarction.json`. Declared acute, the condition gets the
note "6 of 8 records have no STOP date…".

## Incidence

`synthea-incidence` measures how fast new cases of a condition appear: **first events per
1,000 person-years**, in total and by age band and sex, with an exact 95% Poisson
interval. It reads the same condition definitions as `synthea-prevalence`.

```bash
.venv/bin/synthea-incidence /path/to/synthea/output/csv \
    --condition "Myocardial infarction=22298006,401303003,401314000;acute" \
    --condition "Hypertension=59621000" \
    --expected "Hypertension:incidence=7.5" \
    --output-dir ./reports
```

It writes `synthea_incidence.md` and `synthea_incidence.json`, needs at least one condition,
describes without judging, and exits `0` when the report is written and `2` when it cannot
be completed.

### Definitions

| | |
| --- | --- |
| Window | the last `--window-years` years before the reference date (**5** by default): `[ref − N years, ref]` |
| Population | **every patient, deceased included, until their death**; `--alive-only` restricts it to the patients alive at the end |
| Enters | at the later of the window start and birth |
| Leaves | at the earliest of the reference date, death and the first event |
| Prior case | a record of the condition before entering: not at risk, counted |
| Event | the earliest `START` of any of the condition's codes; **first events only** |
| Rate | events / person-years × 1,000; person-time is counted in whole days (a year is 365.25 days) |
| Interval | exact (Garwood) 95% Poisson interval, computed with the standard library |

- **Why the deceased are included.** The profile and the prevalence describe the patients
  alive at the end of the simulation, as the Synthea maintainers advise for a snapshot.
  Incidence measures a period instead: dropping everyone who died during the window would
  drop their time and their events, biasing the rate down for conditions that shorten life
  (survivor bias). The report says so in one line, and `--alive-only` measures the other
  cohort for comparison.
- **Age bands** split each patient's person-years between the bands they go through, at
  the birthdays that start each band; an event counts in the band of the age on its day.
  With a five-year window, the age at the window start would misplace years of time.
- **Left out and counted**: patients with an unusable birth date, born after the reference
  date, dead before the window started, or with an unparseable death date; records whose
  `START` cannot be parsed.
- **First events only.** Other records of an at-risk patient are counted apart: those on
  the day of the first event (the same episode written with another code, as Synthea does
  for myocardial infarction) and those on a later day, which for a condition declared
  `acute` the report describes as repeated episodes that are not counted. Counting episodes
  would need a rule for when two records are the same episode, and is left for later.
- **An event on the day of entry counts and leaves 0 days there**: the total or stratum
  then has events with no person-time, the rate is not defined (shown as "—"), and the
  report says so in a note.

### The exported history

Synthea's CSV export keeps only the last `exporter.years_of_history` years (10 by default,
0 for everything): a condition that ended before that horizon is not in the files, so a
prior case can look new and a window reaching past the horizon misses events. The setting
is recorded in Synthea's run metadata file, as a string (for example `"10"`, written by
`MetadataExporter` from the configuration). With `--metadata` the report uses it and says
how many exported years precede the window; without it the report says it is unknown and
gives the earliest condition record it saw. The official sample appears to have been
exported with its whole history (it holds conditions that ended in the 1960s), but without
its metadata this cannot be confirmed.

When the metadata says `exporter.years_of_history` is greater than 0, **every** analysis
report (`synthea-profile`, `synthea-prevalence`, `synthea-incidence`,
`synthea-observations`, `synthea-validate-module`) shows a notice right after its title
(`synthea-compare` lists the notices of each side under *Notes*):
the dataset is filtered by time and statistics that look back — lifetime prevalence,
"ever" medication use, prior cases in incidence, the earliest records — may rest on
incomplete data. With `0` or without metadata there is no notice; a metadata file without
a usable value gets an "exported history unknown" notice instead. Every JSON report
carries the reading as `export_history` (`years_of_history`, `status`, `metadata_file`,
`cutoff`, `reason`).

The cut-off is the reference date minus 365 × N days — not calendar years, so leap days
stay inside the span. That is how Synthea computes it: `Exporter.filterForExport` keeps
what is after `endTime` minus `Utilities.convertTime("years", N)`, and that conversion
truncates 365.25 to 365 (`(long) 365.25 * value`). Conditions, allergies, medications
and care plans still active after the cut-off are kept; the notice says so.

### Validation

No notebook of
[module-validation](https://github.com/synthetichealth/module-validation) computes incidence
over person-time: `MI Module Validation.ipynb` calls a lifetime proportion an "incidence
rate", and the COVID-19 notebook counts cases per day without a denominator. The
integration suite therefore re-implements the definitions with the `csv` module and
`datetime` only, and checks that events, prior cases and person-days of myocardial
infarction and hypertension match exactly, in total, by sex and by age band, for both
populations.

On the official sample (101 patients followed over 2021-08-17 – 2026-08-17; 7 died before
the window), myocardial infarction has **one** first event in 463.4 person-years: 2.16 per
1,000 person-years, 95% CI 0.05–12.02. The interval shows how little a population of this
size says about a condition this rare.
