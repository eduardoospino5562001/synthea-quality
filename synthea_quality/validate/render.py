"""[VALIDATE] JSON and Markdown renderings of a module validation.

The Markdown is meant to be read top-down by someone checking a module: scope and
reference date; the definitions and the two populations (prevalence counts the patients
alive at the end, incidence follows everyone until death); the population summary; one
summary table of every condition; one table of every reference value next to its
observed rate, inside or outside the 95% CI; then each condition's prevalence and
incidence exactly as ``synthea-prevalence`` and ``synthea-incidence`` show them (their
reference values are already in the table above, so they are not repeated there). When
the module file has medications, the share of each one's population that takes it,
active and ever, follows; with observations, a summary of their values and each one
exactly as ``synthea-observations`` shows it. Expected medication shares join the table
of reference values.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any

from synthea_quality.checks import relationships
from synthea_quality.export_history import notice_lines
from synthea_quality.incidence.render import render_condition as render_incidence
from synthea_quality.indexed.render import render_indexed
from synthea_quality.medications.render import render_medications
from synthea_quality.observations.models import PERCENTILES_NOTE, ObservationResult
from synthea_quality.observations.render import render_definitions as render_value_rules
from synthea_quality.observations.render import render_observation
from synthea_quality.prevalence.models import INCIDENCE
from synthea_quality.prevalence.render import render_condition as render_prevalence
from synthea_quality.profile.models import InputState, SectionStatus
from synthea_quality.profile.render import render_section
from synthea_quality.table_format import fixed, table_cell, trimmed
from synthea_quality.validate.models import ConditionValidation, ModuleValidationReport

MARKDOWN_NAME = "synthea_module_validation.md"
JSON_NAME = "synthea_module_validation.json"


def dumps(report: ModuleValidationReport, *, indent: int | None = 2) -> str:
    return report.to_json(indent=indent) + "\n"


def write_json(report: ModuleValidationReport, path: str | Path) -> Path:
    return _write(path, dumps(report))


def write_markdown(report: ModuleValidationReport, path: str | Path) -> Path:
    return _write(path, render_markdown(report))


def render_markdown(report: ModuleValidationReport) -> str:
    name = report.module.name or Path(report.module_file).stem
    blocks = [
        f"# Module validation: {name}",
        "This report **describes** a Synthea population against the conditions of one "
        "module: their prevalence among the patients alive at the end of the simulation and "
        "their incidence per 1,000 person-years. It states no verdict: each reference value "
        "is shown next to the observed one, inside or outside its 95% confidence interval."
        + (
            " It also gives the share of a population that takes each of the module's "
            "medications."
            if report.medications
            else ""
        )
        + (
            " It also describes the values of the module's observations, with each reference "
            "range next to the observed values."
            if report.observations
            else ""
        ),
    ]
    notice = notice_lines(report.export_history)
    if notice:
        blocks.append("\n".join(notice))
    blocks += [
        _scope(report),
        _reference(report),
        _definitions(report),
        _population(report),
        _summary(report),
        _references(report),
        *(_condition(condition) for condition in report.conditions),
        *([render_medications(report.medications)] if report.medications else []),
        *_observations(report.observations),
        *([_relationships(report)] if report.required_diagnoses else []),
        *([render_indexed(report.indexed)] if report.indexed is not None else []),
    ]
    return "\n\n".join(block.rstrip() for block in blocks) + "\n"


def _relationships(report: ModuleValidationReport) -> str:
    rows = []
    for item in report.required_diagnoses:
        values = [str(item.counts[k]) if item.counts is not None else "—" for k in relationships.CATEGORIES]
        rows.append([table_cell(item.rule.name), *values, table_cell(item.reason or "computed")])
    lines = _table(
        ("Rule", "Prior or same day", "Later only", "Absent from export", "Invalid date", "Status"),
        rows, align=("", "r", "r", "r", "r", ""),
    )
    return "\n".join(["## Required diagnoses", "", relationships.NOTICE, "", *lines])


def _scope(report: ModuleValidationReport) -> str:
    lines = [
        "## Scope",
        "",
        f"- Dataset: `{report.data_dir}`",
        f"- Module file: `{report.module_file}`",
    ]
    if report.module.synthea_modules:
        modules = ", ".join(f"`{m}`" for m in report.module.synthea_modules)
        lines.append(f"- Synthea modules: {modules}")
    if report.module.description:
        lines.append(f"- Description: {report.module.description}")
    lines.append(f"- Generated: {report.generated_at} by synthea-quality {report.tool_version}")
    lines.append("- Tables:")
    for item in report.inputs:
        if item.state is InputState.READ:
            lines.append(f"  - `{item.table}`: {item.rows} rows, for {item.used_for}")
        else:
            lines.append(
                f"  - `{item.table}`: **{item.state.value}** for {item.used_for} — {item.reason}"
            )
    if report.incomplete:
        lines += ["", "**This report is incomplete:** a table it needs could not be read."]
    return "\n".join(lines)


def _reference(report: ModuleValidationReport) -> str:
    reference = report.reference_date
    if reference is None:
        return f"## Reference date\n\n`SKIPPED` — {report.reference_reason}"
    kind = "an **approximation**" if reference.approximate else "exact"
    return (
        f"## Reference date\n\n**{reference.value}** — {kind}, source "
        f"`{reference.source.value}`.\n\n> {reference.detail}"
    )


def _definitions(report: ModuleValidationReport) -> str:
    window = report.incidence_window
    period = f"from **{window.start}** to **{window.end}**" if window else "(no window)"
    lines = [
        "## Definitions and populations",
        "",
        "- **Prevalence** — among the patients **alive at the end of the simulation**: "
        "*point*, those with a record whose `START` is on or before the reference date and "
        "whose `STOP` is empty or after it; *lifetime*, those with a record whose `START` is "
        "on or before it. 95% Wilson interval.",
        f"- **Incidence** — first events per 1,000 person-years {period}, following **every "
        "patient, deceased included, until their death**; patients with a record before the "
        "window are prior cases, not at risk. Exact 95% Poisson interval.",
        "- A patient counts once per condition, whichever of its codes they have.",
    ]
    lines += [f"- {note}" for note in report.notes]
    return "\n".join(lines)


def _population(report: ModuleValidationReport) -> str:
    sections = [render_section(section, level=3) for section in report.population]
    followed = report.cohort.get("followed")
    lead = (
        f"Alive at the end: **{report.alive if report.alive is not None else '—'}** "
        f"(the prevalence denominator). Followed for incidence: "
        f"**{followed if followed is not None else '—'}**."
    )
    return "\n\n".join(["## Population summary", lead, *sections])


def _summary(report: ModuleValidationReport) -> str:
    rows = []
    for condition in report.conditions:
        safe_name = table_cell(condition.name)
        name = f"{safe_name} (acute)" if condition.acute else safe_name
        p = condition.prevalence
        i = condition.incidence
        computed_p = p.status is SectionStatus.COMPUTED
        rows.append(
            (
                name,
                _proportion(p.point) if computed_p else "—",
                _proportion(p.lifetime) if computed_p else "—",
                _incidence(i.rate) if i.status is SectionStatus.COMPUTED else "—",
            )
        )
    table = _table(
        ("Condition", "Point prevalence (95% CI)", "Lifetime prevalence (95% CI)",
         "Incidence per 1,000 person-years (95% CI)"),
        rows,
        align=("", "r", "r", "r"),
    )
    return "## Summary\n\n" + "\n".join(table)


def _references(report: ModuleValidationReport) -> str:
    rows = []
    for condition in report.conditions:
        for item in condition.references:
            is_rate = item.expected.measure == INCIDENCE
            label = "incidence per 1,000 PY" if is_rate else f"{item.expected.measure} prevalence"
            rows.append(_reference_row(condition.name, label, item, is_rate=is_rate))
    medication_rows = [
        _reference_row(medication.name, f"{item.expected.measure} share", item)
        for medication in report.medications
        for item in medication.expected
    ]
    rows += medication_rows
    if not rows:
        what = "prevalence, incidence or medication share" if report.medications else (
            "prevalence or incidence"
        )
        return f"## Reference values\n\nThe module file gives no expected {what}."
    table = _table(
        ("Condition or medication" if medication_rows else "Condition", "Measure", "Reference",
         "Observed", "95% CI", "Position", "Source"),
        rows,
        align=("", "", "r", "r", "r", "", ""),
    )
    return (
        "## Reference values\n\nShown for comparison, not as a verdict.\n\n" + "\n".join(table)
    )


def _reference_row(name: str, label: str, item: Any, *, is_rate: bool = False) -> tuple:
    show = _rate_number if is_rate else _percent
    interval = item.observed.interval
    ci = "—" if interval is None else f"{show(interval[0])}–{show(interval[1])}"
    position = f"{item.position} the 95% CI" if item.position else "no interval"
    return (
        table_cell(name),
        label,
        show(item.expected.value),
        show(item.observed.value),
        ci,
        position,
        table_cell(item.expected.source) if item.expected.source else "—",
    )


def _condition(condition: ConditionValidation) -> str:
    title = f"{condition.name} (declared acute)" if condition.acute else condition.name
    return "\n\n".join(
        [
            f"## Condition: {title}",
            render_prevalence(
                replace(condition.prevalence, expected=()), level=3, title_prefix="Prevalence: "
            ),
            render_incidence(
                replace(condition.incidence, expected=()), level=3, title_prefix="Incidence: "
            ),
        ]
    )


def _observations(observations: tuple[ObservationResult, ...]) -> list[str]:
    if not observations:
        return []
    rows = []
    for item in observations:
        population = table_cell(item.cohort.condition) if item.cohort else "alive"
        if item.status is SectionStatus.SKIPPED:
            rows.append((table_cell(item.name), f"`{item.code}`", population, *("—",) * 5))
            continue
        for group in item.groups:
            s = group.summary
            comparison = group.reference_range
            if comparison is None:
                in_range = "—"
            elif comparison.status is SectionStatus.SKIPPED:
                in_range = "not compared"
            else:
                in_range = f"{comparison.below} / {comparison.within} / {comparison.above}"
            rows.append(
                (
                    table_cell(item.name),
                    f"`{item.code}`",
                    population,
                    f"`{group.units}`" if group.units else "—",
                    s.n,
                    trimmed(s.median) if s.median is not None else "—",
                    (
                        f"{trimmed(s.p25)}–{trimmed(s.p75)}"
                        if s.p25 is not None and s.p75 is not None
                        else "—"
                    ),
                    in_range,
                )
            )
    table = _table(
        ("Observation", "Code", "Population", "Units", "Patients", "Median", "P25–P75",
         "Below / within / above range"),
        rows,
        align=("", "", "", "", "r", "r", "r", "r"),
    )
    summary = "\n\n".join(
        [
            "## Observation values",
            "The latest value of each patient; details, strata and what was left out follow. "
            "A reference range is shown for comparison, not as a verdict.",
            "\n".join(table)
            + (
                f"\n\n{PERCENTILES_NOTE}"
                if any(
                    g.summary.percentiles_withheld for item in observations for g in item.groups
                )
                else ""
            ),
            render_value_rules(level=3),
        ]
    )
    return [summary, *(render_observation(item, level=2) for item in observations)]


def _proportion(rate: Any) -> str:
    interval = rate.interval
    if rate.value is None or interval is None:
        return "—"
    return f"{_percent(rate.value)} ({_percent(interval[0])}–{_percent(interval[1])})"


def _incidence(rate: Any) -> str:
    interval = rate.interval
    if rate.value is None or interval is None:
        return "—"
    return f"{_rate_number(rate.value)} ({_rate_number(interval[0])}–{_rate_number(interval[1])})"


def _percent(value: float | None) -> str:
    return "—" if value is None else f"{fixed(value * 100, 2)}%"


def _rate_number(value: float | None) -> str:
    return "—" if value is None else fixed(value, 2)


def _table(
    header: Iterable[str], rows: Iterable[Iterable[Any]], *, align: Iterable[str]
) -> list[str]:
    header = list(header)
    separators = ["---:" if a == "r" else "---" for a in align]
    lines = ["| " + " | ".join(header) + " |", "| " + " | ".join(separators) + " |"]
    lines += ["| " + " | ".join(str(cell) for cell in row) + " |" for row in rows]
    return lines


def _write(path: str | Path, text: str) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return target
