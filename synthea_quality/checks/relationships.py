"""Informational checks of a simulation profile against exported patient events."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd

from synthea_quality.prevalence.definitions import DefinitionError
from synthea_quality.profile.dates import parse_date_only, parse_timestamps

NOTICE = (
    "Informational only. Each patient counts once per rule, at their earliest exported event. "
    "Absence in a truncated export does not prove that the patient never had the diagnosis."
)
CATEGORIES = ("prior_or_same_day", "later_only", "absent_from_export", "invalid_date")
COLUMNS = ("PATIENT", "CODE", "START")


@dataclass(frozen=True)
class Rule:
    name: str
    table: str
    codes: tuple[str, ...]
    required_codes: tuple[str, ...]


@dataclass(frozen=True)
class Result:
    rule: Rule
    counts: dict[str, int] | None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self.rule), "counts": self.counts, "reason": self.reason,
                "state": "skipped" if self.reason else "computed"}


def _codes(value: Any, label: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value or any(not isinstance(c, str) or not c.strip() for c in value):
        raise DefinitionError(f"{label} needs a non-empty list of code strings")
    if any("|" in c for c in value):
        raise DefinitionError(f"{label}: codes are matched by CODE alone; give them without SYSTEM")
    return tuple(dict.fromkeys(c.strip() for c in value))


def load_rules(data: dict[str, Any]) -> tuple[Rule, ...]:
    if "required_diagnoses" not in data:
        return ()
    items = data["required_diagnoses"]
    if not isinstance(items, list) or not items:
        raise DefinitionError("required_diagnoses needs a non-empty list")
    rules: list[Rule] = []
    for i, item in enumerate(items):
        label = f"required_diagnoses[{i}]"
        if not isinstance(item, dict) or set(item) != {"name", "table", "codes", "required_codes"}:
            raise DefinitionError(f"{label} expects only name, table, codes and required_codes")
        name = item["name"]
        if not isinstance(name, str) or not name.strip() or any(r.name == name.strip() for r in rules):
            raise DefinitionError(f"{label} needs a unique non-empty name")
        if item["table"] not in ("conditions", "medications"):
            raise DefinitionError(f"{label} table must be conditions or medications")
        rules.append(Rule(name.strip(), item["table"], _codes(item["codes"], f"{label}.codes"),
                          _codes(item["required_codes"], f"{label}.required_codes")))
    return tuple(rules)


def _days(rows: pd.DataFrame) -> pd.Series:
    dates = rows["START"].astype("string")
    days = parse_date_only(dates).values
    return days.fillna(parse_timestamps(dates).values.dt.normalize())


def evaluate(rule: Rule, conditions: pd.DataFrame, events: pd.DataFrame) -> Result:
    """Check any required code against the earliest event, irrespective of current survival."""
    selected = events[events["CODE"].isin(rule.codes)]
    diagnoses = conditions[conditions["CODE"].isin(rule.required_codes)]
    for rows, table in ((selected, rule.table), (diagnoses, "conditions")):
        patients = rows["PATIENT"].astype("string")
        if patients.isna().any() or patients.str.strip().eq("").any():
            return Result(rule, None, f"missing PATIENT in selected {table} records")

    event_days = _days(selected)
    diagnosis_days = _days(diagnoses)
    first = event_days.groupby(selected["PATIENT"]).min()
    required = diagnosis_days.groupby(diagnoses["PATIENT"]).min().reindex(first.index)
    bad_event = first.index.isin(selected.loc[event_days.isna(), "PATIENT"])
    bad_diagnosis = first.index.isin(diagnoses.loc[diagnosis_days.isna(), "PATIENT"])
    # An undated event can precede any known date. An undated diagnosis cannot
    # invalidate proof that a dated diagnosis already preceded the first event.
    satisfied = (required <= first) & ~bad_event
    invalid = (bad_event | bad_diagnosis) & ~satisfied
    return Result(rule, {
        "prior_or_same_day": int(satisfied.sum()),
        "later_only": int(((required > first) & ~invalid).sum()),
        "absent_from_export": int((required.isna() & ~invalid).sum()),
        "invalid_date": int(invalid.sum()),
    })
