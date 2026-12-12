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
