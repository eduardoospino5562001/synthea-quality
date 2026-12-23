# Module validation

[README](../README.md) · [Validate a module in 3 steps](#validate-a-module-in-3-steps)

## Validate a module in 3 steps

`synthea-validate-module` puts the [population](population.md) and [cohort](cohorts.md) analyses behind one command. Given a generated
population and a file describing a module's conditions, it writes one report with a
summary of the population, the prevalence (among the patients alive at the end) and the
incidence (per 1,000 person-years, deceased included until death) of each condition, and
every reference value next to the observed one, inside or outside its 95% confidence
interval. It states no verdict.

**1. Generate a population** with Synthea, exporting CSV and the whole history:

```bash
./run_synthea -p 10000 --exporter.csv.export=true --exporter.years_of_history=0
```

This writes `output/csv/` and, by default, the run's metadata (`output/metadata/*.json`),
which holds the exact end of the simulation and `exporter.years_of_history`.

**2. Describe the module.** Copy `examples/myocardial_infarction.json` and put in your
module's condition codes and reference values:

```json
{
  "module": {"name": "Myocardial infarction",
             "synthea_modules": ["myocardial_infarction.json", "heart/stemi_pathway.json",
                                 "heart/nsteacs_pathway.json"]},
  "conditions": [
    {"name": "Myocardial infarction",
     "codes": ["22298006", "401303003", "401314000"],
     "acute": true,
     "expected": {"lifetime": 0.03, "incidence": 2.5,
                  "source": "illustrative — replace with a cited reference"}}
  ]
}
```

A condition groups the codes of one disease (a patient counts once); codes are SNOMED CT
unless written `SYSTEM|CODE`. `acute` is declared, never inferred. `point` and `lifetime`
are proportions; `incidence` is per 1,000 person-years. The example's values are
placeholders, not reference data. It uses the three acute myocardial infarction codes,
without `History of myocardial infarction (situation)` (`399211009`), so on the official
sample it counts 6/99 alive patients, not the 7/99 of the notebook comparison in
[Validation against module-validation](population.md#validation-against-module-validation), whose text search also picks up that
history code.

**3. Run it:**

```bash
.venv/bin/synthea-validate-module output/csv \
    --module my_module.json \
    --metadata output/metadata/<run>.json \
    --output-dir reports
```

It writes `reports/synthea_module_validation.md` and `.json`. Options: `--window-years N`
for the incidence window (5 by default), `--age-bands` for the strata, and
`--reference-date` instead of `--metadata`. The numbers are the ones `synthea-prevalence`
and `synthea-incidence` report for the same conditions: the command reuses their
computations, and the test suite checks that they are identical.

**Observations (optional).** A module file may also list `observations` — the values the
module records, such as blood pressure — each with an optional cohort (a condition of the
same file) and reference range. `examples/hypertension.json` is a complete example; see
[Observation values](cohorts.md#observation-values). The report then adds a summary table of the observations and
each one exactly as `synthea-observations` shows it. A file with observations may leave
`conditions` out, unless a cohort names one.

**Medications (optional).** A module file may also list `medications`: the report gives the
share of a cohort (or of every alive patient) with each one, active at the reference date
and ever, with a 95% Wilson interval. See [Medications in a cohort](cohorts.md#medications-in-a-cohort); there is no
separate command.

## Optional diagnosis checks

Use [diabetes_relationships.json](../examples/diabetes_relationships.json) with
either command. The rules can stand alone or accompany the usual profile sections.

```bash
synthea-validate-module before --module examples/diabetes_relationships.json --reference-date 2026-01-01 --output-dir check
synthea-compare before after --module examples/diabetes_relationships.json --reference-date 2026-01-01 --output-dir diff
```

Each entry in `required_diagnoses` has a unique `name`, an event `table` of
`conditions` or `medications`, and two non-empty lists of strings. `codes` selects
events and `required_codes` selects any qualifying diagnosis in conditions.csv.
Both tables need PATIENT, CODE and START. Codes match exactly as text, by `CODE`
alone: `SYSTEM|CODE` is rejected. A misspelled block name such as
`required_diagnosis` is an error in any module file, not an ignored block.

Each rule counts a patient once across the whole export, including deceased
patients. It compares the earliest selected event with the earliest qualifying
diagnosis by UTC day. The reference date and population filters do not restrict
these checks. Each patient falls into one category.

- `prior_or_same_day` means a qualifying diagnosis was recorded by the event day.
- `later_only` means the first diagnosis was recorded after the first event.
- `absent_from_export` means no matching diagnosis appears in this export.
- `invalid_date` means at least one event date is missing or invalid, or an
  undated diagnosis makes the order uncertain. A dated prior diagnosis still
  establishes the relationship when another diagnosis has an invalid date.

START accepts YYYY-MM-DD and UTC timestamps such as 2026-01-01T12:30:00Z.
A missing input, missing required column or unidentified selected patient
skips the affected rule with a reason. A readable table with no matching events
yields zero patients. Truncated histories can omit earlier diagnoses. These
counts describe the simulation profile and do not establish a clinical failure.

Validation JSON includes the rule counts under `required_diagnoses.rules`.
Comparison JSON includes the definitions under the same key and the counts
under `comparisons` with `key.block` equal to `required_diagnoses`. The Markdown
details include unchanged counts too. Profiles without these rules retain their
existing reports.

## Experimental module attribute scan

```bash
python scripts/check_module_attributes.py synthea/src/main/resources/modules --java-source synthea/src/main/java
python scripts/check_module_attributes.py synthea/src/main/resources/modules --java-source synthea/src/main/java --json > attributes.json
```

The script lists the attributes that modules read and nothing assigns. Supply
Synthea's modules directory. All its JSON files must be modules. The script scans every
subdirectory before resolving names.

| Counts as a read | Counts as an assignment |
| --- | --- |
| `attribute` in conditions, observations and counters | `assign_to_attribute` |
| `referenced_by_attribute` and `value_attribute` | `SetAttribute` with a value, and `Counter` |
| `attributes` of `sampled_data`, and `axis_attribute_x` of a chart, except `time` | |
| attribute columns of `lookup_tables`, except `age` and `time` | attribute outputs of `Physiology` |
| `reason`, unless it names a state | Java assignments, with `--java-source` |

A `reason` can name a state of its own module or of a submodule it calls, because the
engine adds a completed submodule's history to its caller. A submodule cannot see the
states of its caller. A `SetAttribute` without a value clears the attribute, so it is not
an assignment. A distribution with a `default` works without its attribute, so
those are listed apart in the JSON, under `with_default`. Each file, state, field and
name combination counts once.

`--java-source` recognizes `attributes.put(...)` with a literal, a string constant or a
loop over an array of names. It is a text pattern, not a Java parser: it cannot tell the
patient from another person, such as the mother created for a newborn. Exporters are left
out because they run after the modules. Without this option, attributes such as `smoker`
are listed even though Java assigns them.

With Java sources, the scan found 24 unresolved references on the #1802 base and 19 on
its head. The five removed references correspond to the three spelling errors in that PR.
The other 19 use twelve names that no module or Java class assigns. Some nearly match an
assigned name, such as `UTI_ambulatory` and `UTI_Ambulatory`. Others may be deliberate
extension points, such as `dental_module_override`.

Limits: the scan does not read `#{...}` expressions, establish execution order or check
whether a counter was initialized. A matching write elsewhere can mask an unreachable
assignment, and the same misspelling in a read and a write is not detected. Findings are
advisory and return exit code 0. Invalid input returns 2. A lookup table that is not found
is listed. The script writes only to stdout and stderr.
