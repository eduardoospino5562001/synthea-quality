# Developer guide

[README](../README.md) · [Architecture](#architecture) · [Contributing and development](#contributing-and-development) · [Testing](#testing)

## Architecture

```
Synthea CSV directory
    │
    ├─ discovery       which known tables are present, which files are unknown, and any name that
    │                  could be a table but is not a readable file
    ├─ schema contract header compared with the versioned contract → COMPATIBLE / INCOMPATIBLE / UNKNOWN
    ├─ structure       every row must have as many fields as its header, checked before any check runs
    ├─ loader          safe reading: text identifiers, no silent data loss, one table at a time
    │
    ├─ checks/keys       primary keys (nulls, duplicates) and foreign keys (orphans)
    ├─ checks/quality    exact duplicate rows, empty columns, null metrics, date formats
    ├─ checks/temporal   START <= STOP, BIRTHDATE <= DEATHDATE, events before birth
    │
    └─ DatasetReport    structured, versioned result: status, severity, metrics, samples
            │
            ├─ JSON      deterministic, for automation
            └─ Markdown  for a person
                    ▲
                  CLI        synthea-quality <dataset> --output-dir <dir>
```

The layers stay apart on purpose. Check modules only ever see data that was already
loaded, and renderers only ever see a report: rendering reads no CSV and runs no check, so
a JSON report reproduces its Markdown exactly, and the same input always produces the same
output apart from the timestamp. A name that could be a table but is not a readable file —
a directory called `encounters.csv`, a symbolic link that resolves to nothing — is recorded
in the report as an ignored entry with its reason, and the table it names still counts as
missing: that is a fact to report, never a defect of the data.

## Contributing and development

```bash
uv venv --python 3.11
uv pip install -e ".[dev]"
.venv/bin/pytest -m "not integration"        # fast suite
python scripts/fetch_official_sample.py      # acceptance dataset, outside the repository
.venv/bin/pytest                             # everything, acceptance included
```

Four house rules shape the code, and a change is expected to follow them:

1. **Confirm before coding.** A rule needs Synthea's documentation, the generator source and
   a measurement on the reference sample. A rule derived from a column name alone is a bug.
2. **Never invent a verdict.** A missing table, a missing column or an unreadable file means
   `SKIPPED` with a reason, not a guess; nothing to validate means `NOT_APPLICABLE`.
3. **Findings are deterministic and reproducible**, and a report states the scope it
   actually observed and nothing more.
4. **Provenance travels with the result.** Every rule records where it came from; every
   measurement records which dataset produced it.

```
synthea_quality/
    __init__.py       package root (no heavy imports)
    __main__.py       python -m synthea_quality
    cli.py            command line entry point and exit codes
    errors.py         expected, user-actionable errors
    models.py         structured results (CheckResult, DatasetReport)
    discovery.py      which tables a dataset directory contains
    loader.py         safe CSV reading (text identifiers, no silent data loss)
    checks/
        keys.py       primary key and foreign key integrity
        quality.py    duplicate rows, empty columns, nulls, date shapes
        temporal.py   start <= stop, birth <= death, event >= birth
    profile/
        models.py     structured profile (DatasetProfile, ProfileSection, ReferenceDate)
        dates.py      strict parsing of Synthea's date shapes, with losses counted
        reference.py  the reference date ("end of the simulation") and its provenance
        population.py alive patients, their identifiers, ages, age bands (reusable)
        codes.py      most common codes of each clinical table among the alive
        ranking.py    ties at a top-N cut
    prevalence/
        models.py     rates with Wilson intervals, results (PrevalenceReport)
        social.py     versioned list of social and administrative codes, with provenance
        definitions.py  --condition, --conditions and --expected
        compute.py    point and lifetime prevalence, strata, general table
        build.py      one dataset directory into a report
        render.py     JSON and Markdown renderings
        cli.py        synthea-prevalence entry point
    incidence/
        poisson.py    exact (Garwood) Poisson interval, standard library only
        models.py     rates per 1,000 person-years, results (IncidenceReport)
        compute.py    window, time at risk, first events, age-band split
        build.py      one dataset directory into a report, exported history
        render.py     JSON and Markdown renderings
        cli.py        synthea-incidence entry point
    validate/
        models.py     module file and ModuleValidationReport
        build.py      one module over one dataset, from the existing computations
        render.py     JSON and Markdown renderings
        cli.py        synthea-validate-module entry point
    dataset.py        how every analysis report opens a dataset
        demographics.py  population, age, distributions, date range, completeness
        build.py      profile one dataset directory
        render.py     JSON and Markdown renderings
        cli.py        synthea-profile entry point
    reporting/
        build.py      aggregate one dataset into a DatasetReport
        json_report.py  deterministic JSON serialisation
        markdown.py   human-readable rendering
    schema/
        tables.py     the 19 Synthea CSV tables and their expected columns
        contract.py   versioned contracts + header matching
        keys.py       confirmed primary/foreign key rules
        quality.py    confirmed date columns and their formats
        temporal.py   confirmed temporal relations
tests/
    test_package.py  test_models.py  test_discovery.py  test_schema_tables.py
    test_contract.py  test_loader.py  test_keys_catalogue.py  test_checks_keys.py
    test_quality_rules.py  test_checks_quality.py
    test_temporal_rules.py  test_checks_temporal.py
    test_report_model.py  test_reporting.py  test_cli.py
    test_profile_models.py  test_profile_reference.py  test_profile_demographics.py
    test_profile_codes.py  test_profile_build.py  test_profile_render.py  test_profile_cli.py
    test_prevalence_models.py  test_prevalence_social.py  test_prevalence_definitions.py
    test_prevalence_compute.py  test_prevalence_build.py  test_prevalence_render.py
    test_prevalence_cli.py
    test_incidence_models.py  test_incidence_compute.py  test_incidence_build.py
    test_incidence_render.py  test_incidence_cli.py  test_dataset.py
    test_validate_models.py  test_validate_build.py  test_validate_render.py
    test_validate_cli.py
    integration/
        test_acceptance_official_sample.py   end-to-end acceptance run
        test_profile_official_sample.py      synthea-profile on the official sample
        test_prevalence_official_sample.py   synthea-prevalence: recount and MI notebook
        test_incidence_official_sample.py    synthea-incidence: independent recount
        test_validate_official_sample.py     synthea-validate-module: same numbers as the others
        test_markdown_layout.py              headings and tables of every report
scripts/
    fetch_official_sample.py   download the sample, never into the repository
    extract_social_codes.py    regenerate the social code list from a Synthea checkout
examples/
    myocardial_infarction.json example module file (illustrative reference values)
docs/
    acceptance.md              baseline: dataset, numbers, how to reproduce
```

The layout grew one vertical slice at a time and new modules appear only when a check needs
them.

## Testing

| Suite | Command | Needs the dataset | What it is |
| --- | --- | --- | --- |
| Fast | `.venv/bin/pytest -m "not integration"` | no | 1405 unit and component tests, about 25 seconds |
| Acceptance | `.venv/bin/pytest -m integration` | yes | 91 end-to-end tests that run the commands as a user would, about 90 seconds |
| Everything | `.venv/bin/pytest` | optional | both; the acceptance tests skip with a clear message when the dataset is absent |

The acceptance suite needs the official sample, downloaded outside the repository:

```bash
python scripts/fetch_official_sample.py     # → ~/synthea-sample-data/csv-latest
```

An existing extraction can be used instead with
`SYNTHEA_QUALITY_SAMPLE=/path/to/csv-latest .venv/bin/pytest -m integration`.

### Continuous integration

[`.github/workflows/ci.yml`](../.github/workflows/ci.yml) runs on `push` and `pull_request` targeting `main` and on a weekly `schedule` (`0 9 * * 1`, Mondays at `09:00 UTC`) with `TZ=UTC`:

- **`lint-and-typecheck`** (Python 3.11, `push`/`pull_request` only): runs `ruff check .` and checks `mypy` against [`scripts/mypy-baseline.txt`](../scripts/mypy-baseline.txt), failing on any new error.
- **`unit-tests`** (Python 3.11 and 3.12, `push`/`pull_request` only): runs `pytest -q -m "not integration" --cov --cov-report=term-missing --cov-report=html --cov-report=xml`, measuring line and branch coverage and uploading HTML and XML reports as workflow artifacts (`coverage-unit-py3.11`, `coverage-unit-py3.12`).
- **`integration-tests`** (Python 3.11 and 3.12, `push`/`pull_request` only): downloads (with cache) the pinned official Synthea sample archive (`synthetichealth/synthea-sample-data` commit `9959d917`), verifies both its ZIP SHA-256 and extracted CSV dataset digest (`7ecb7460…769d`), and runs `pytest -q -m integration`.
- **`dependency-security`** (`Dependency Security`, Python 3.11, runs on `push`, `pull_request`, and the weekly Monday `09:00 UTC` schedule): runs `pip-audit` against the installed production and development dependencies and uploads `pip-audit-report.json` as the `pip-audit-report` workflow artifact.

Pip dependencies are cached against [`pyproject.toml`](../pyproject.toml), and the sample archive is cached with `actions/cache`.

### Code coverage

Line and branch coverage across `synthea_quality` are configured in [`pyproject.toml`](../pyproject.toml) under `[tool.coverage.run]` and `[tool.coverage.report]`. Both line and branch coverage are measured without enforcing a minimum threshold yet.

Run coverage locally on the fast unit suite:

```bash
.venv/bin/pytest -m "not integration" --cov --cov-report=term-missing --cov-report=html --cov-report=xml
```

Run coverage locally across the full suite (including integration tests when the sample is present):

```bash
.venv/bin/pytest --cov --cov-report=term-missing --cov-report=html --cov-report=xml
```

Generated outputs:

- **Terminal summary**: per-file statement and branch percentages, with `Missing` line numbers and partial branches (formatted as `line->branch`).
- **`htmlcov/index.html`**: browsable line-by-line and branch-level HTML report.
- **`coverage.xml`**: Cobertura XML report for tooling integration.

Each CI run on GitHub Actions also uploads `coverage-unit-py3.11` and `coverage-unit-py3.12` as workflow artifacts (retained for 14 days), which can be downloaded from the run summary page.

### Dependency security

[`.github/dependabot.yml`](../.github/dependabot.yml) schedules weekly pull requests every Monday at `09:00 UTC` targeting `main` for both `pip` packages and `github-actions` workflows (up to 5 open PRs per ecosystem, without auto-merge).

Run the vulnerability audit locally from `.venv`:

```bash
.venv/bin/pip-audit --skip-editable --desc on --format json --output pip-audit-report.json
```

The audit checks all installed direct and transitive production and development dependencies (excluding the editable `synthea-quality` package itself) and exits non-zero if any known vulnerability is detected. In GitHub Actions, the `dependency-security` job uploads `pip-audit-report.json` as the `pip-audit-report` workflow artifact with 14-day retention.
