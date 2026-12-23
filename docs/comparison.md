# Comparing Synthea runs

[README](../README.md) · [Compare two datasets](#compare-two-datasets)

See the demo reports for a [small change](https://github.com/eduardoospino5562001/synthea/pull/2) and a [large change](https://github.com/eduardoospino5562001/synthea/pull/3) in the Synthea fork. To configure a module, follow the [module guide](modules.md).

## Compare two datasets

`synthea-compare` describes what changes between two Synthea datasets measured with the
same module file: a baseline and a candidate, for example the same module before and
after a change, or two runs of the generator with different settings. It runs
`synthea-validate-module` over both directories with the same parameters and writes
`synthea_compare.md` and `synthea_compare.json`. Neither directory is modified.

```bash
.venv/bin/synthea-compare ~/synthea-sample-data/csv-latest /path/to/candidate/csv \
    --module examples/myocardial_infarction.json \
    --reference-date 2026-01-01 \
    --output-dir reports
```

Pass an analysis profile to `--module`. It needs a non-empty `conditions`,
`observations` or `medications` list. A Synthea simulation file with `states`
describes how to generate data. See [an example profile](../examples/covid19.json)
for the separate analysis format.

The report has five blocks: the population, the prevalence and incidence of the module's
conditions, its observations, its medications, and its indexed cohort when the file
declares one. Each figure carries both values, the difference (`candidate - baseline`) in
its own unit and the relative difference, which is empty when the baseline is zero. The
JSON adds the 95% interval, the numerator and the denominator of both sides and the
provenance of each side (directory, module, reference date, years of history and the
tables read), so a later test can use the counts without reading the CSVs again.

The Markdown is written for a GitHub comment: a title and a headline saying how many
figures changed and how many were compared. Always visible below them are the notices that
change how the figures read (reference dates or years of history that differ, a reference
date that is approximate or missing, notes that differ between the two sides), every figure
not compared with why, and the largest changes (the 20 largest, `--top N` to change them).
Everything else folds inside `<details>`, which some viewers outside GitHub show as plain
text: the datasets, the reference dates, the notes both sides share, one section per block and the
parts of the validation report the comparison does not extract. A table one side cannot
read becomes `skipped` with its reason, never a zero. Units: proportions in percent and
their differences in percentage points, incidence per 1,000 person-years, ages, observation
values and plain numbers with 2 decimals, and counts and days as integers.

The console prints the same headline, notices, figures not compared and largest changes as
plain text, built from the same data and without HTML, followed by where the two reports
are. With no change and nothing to flag, that is the headline and the paths.

Compared with a copy of the sample with the myocardial infarction rows of two patients
removed, the console reads:

```
synthea-compare (synthea-quality 0.15.1)
Comparison: Myocardial infarction

11 of 46 figures changed. 46 of 46 figures compared, 0 not compared. Only these figures are compared, not every row of the CSV files.

Largest changes (showing 11 of 11):
Block       Element                Measure    Stratum  Baseline           Candidate         Difference  Relative
conditions  Myocardial infarction  incidence           2.16 (0.05–12.04)  0.00 (0.00–7.85)  -2.16       -100.00%
...

Population:  22 figures: 22 compared (0 changed, 22 unchanged), 0 skipped, 0 only in the baseline, 0 only in the candidate
Conditions:  24 figures: 24 compared (11 changed, 13 unchanged), 0 skipped, 0 only in the baseline, 0 only in the candidate

Baseline:   /path/to/baseline/csv
Candidate:  /path/to/candidate/csv
Module:     examples/myocardial_infarction.json

Reports:
  reports/synthea_compare.md
  reports/synthea_compare.json
```

and the first row of the *Largest changes* table in the Markdown is the largest change:

```
| conditions | Myocardial infarction | incidence |  | 2.16 (0.05–12.04) | 0.00 (0.00–7.85) | -2.16 | -100.00% |
```

Options: `--reference-date`, or `--metadata-baseline` with `--metadata-candidate` (one
metadata file per run), `--window-years` and `--age-bands` with the same meaning as in
`synthea-validate-module`, and `--output-dir` for the two reports. It exits `0` when the
report was written, whatever was skipped, and `2` when it could not be completed.

The report describes differences; it does not decide whether they are acceptable. It has
no expected value, no threshold and no verdict: a change is a fact about the two
datasets, and whether a change matters depends on the statistic and on the size of the
population. Comparing a change with a threshold is a separate, later step.

### Compare medication costs

```bash
synthea-compare before after --module examples/medication_costs.json --medication-costs --output-dir reports
```

This optional block includes **all exported rows** for each distinct medication
code in the profile. It includes deceased patients and ignores cohort and reference
date filters. The export's own history limits still apply. Standard profile figures
retain their original scope. This analysis cannot establish the prescribed dose.

For each code, the report counts rows and distinct patients, averages `BASE_COST`
and sums `PAYER_COVERAGE`, `TOTALCOST` and `DISPENSES`. Changes in volume or patient
mix can change totals. Differences are candidate minus baseline. The console and
Markdown show changed and skipped metrics in code order, limited by `--top`.

JSON adds `medication_costs` only with the flag. Its `results` contain all codes
and metrics, including unchanged ones. Standard totals such as `changed` exclude
this block. Amounts are decimal strings in the source units. Sums are exact and
each mean is rounded to 12 decimal places before comparison. Counts are integers.
Amounts accept plain signed decimals with up to 24 integer and 12 fractional
digits. Dispenses must be nonnegative integers of up to 24 digits.

Scientific notation is reported as invalid. Only these aggregates are compared:
differences between rows that cancel out leave the sums and the mean unchanged.

A missing table, absent code or missing column gives a reason instead of a zero.
An empty or invalid cell skips that metric for the code, with missing and invalid
counts on the affected side. Other complete metrics remain comparable.

### Prepare a PR comparison comment

From a checkout of this repository, with two already-built Synthea directories:

```bash
mkdir -p reports
scripts/pr_compare.sh /path/to/base-build /path/to/pr-build \
    examples/myocardial_infarction.json 1 1000 reports/pr-comparison 20260101
.venv/bin/python scripts/pr_comment.py reports/pr-comparison/synthea_compare.md \
    > reports/pr-comparison/comment.md
```

Each build must contain an executable `run_synthea`, and the output directory must
be absent or empty; its parent directory must exist. The script runs both builds
with the same patient and clinician seed and population size, enables CSV export,
then calls `synthea-compare` with the module file and each run's metadata. It writes
the exports under `base/` and `pr/` and `synthea_compare.md` and `.json` at the output
directory's root.

The required seventh argument, `REFERENCE_DATE`, uses `yyyyMMdd` format and is
passed as both `-r` and `-e` to both builds. Fixing these dates keeps runs
independent of the current day.

The script sets `TZ=UTC` for both builds. With the same seed, population and
dates, Synthea's output was observed to change with the machine's time zone
(61,536 encounters at UTC-5, 61,465 at UTC), so fixing the zone keeps runs on
different machines comparable. The cause inside Synthea has not been identified.
Other environment differences, such as the JDK, are not fixed by this setting.

`pr_comment.py` prepares the Markdown for a PR comment; it does not publish it. Reports
up to 65,536 characters are kept in full. Longer reports are cut at a line boundary
(by characters if a single line exceeds the available space), reserving room for a
notice pointing to the full report in the workflow's `synthea-compare-report` artifact.
The limit counts characters, not UTF-8 bytes, and includes the notice. A workflow using
this formatter must upload that artifact and publish `comment.md` separately; the fork
workflow and its live demonstration are not part of these scripts.
