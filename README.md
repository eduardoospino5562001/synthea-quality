# synthea-quality

Check a [Synthea](https://github.com/synthetichealth/synthea) CSV export for broken
references, duplicate rows, missing values and inconsistent dates. The checker reads
the original files without changing them and writes Markdown and JSON reports.

You can also compare two runs to see how a change to a Synthea module affects
the simulated population. These comparisons describe differences without assigning
a pass or fail.

## Check your first export

Use **Python 3.11+** and a directory of Synthea CSV files, such as `output/csv`.
From a macOS or Linux terminal, replace `/path/to/synthea/output/csv` with that directory.

```bash
git clone https://github.com/eduardoospino5562001/synthea-quality.git
cd synthea-quality
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/synthea-quality /path/to/synthea/output/csv --output-dir reports
```

Open `reports/synthea_quality_report.md` to review findings. For automation, use
`reports/synthea_quality_report.json`.

A **FAIL** identifies a rule violation, such as an encounter that ends before it
starts. A **WARNING** flags something worth reviewing, such as a repeated row.
Check schema compatibility and skipped checks even when the exit code is zero.

## Compare a pull request

[Compare a baseline and a candidate](docs/comparison.md) using the same module,
seed, population size and dates. See how the report changes when the probability
of pre-hospital death after myocardial infarction changes from 0.20 to
[0.25](https://github.com/eduardoospino5562001/synthea/pull/2) or [0.90](https://github.com/eduardoospino5562001/synthea/pull/3) in a demo fork.

## Documentation

- [Quality checks](docs/checks.md) — installation options, schema, findings and exit codes
- [Module validation](docs/modules.md) — generate a population and configure a module
- [Population analysis](docs/population.md) — profiles, reference dates, prevalence and incidence
- [Observations and cohorts](docs/cohorts.md) — lab values, medications and indexed outcomes
- [Scope and limitations](docs/scope.md) — supported data, performance and roadmap
- [Development](docs/development.md) — architecture, testing, CI, coverage and dependency audits

## License

Independent project under the [Apache License 2.0](LICENSE). See [NOTICE](NOTICE)
for attribution. This project is not an official MITRE or Synthea release.
