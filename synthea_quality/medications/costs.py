"""Optional full-export medication aggregates, independent of clinical cohorts."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from decimal import Decimal, localcontext
from typing import Any

import pandas as pd

COLUMNS = ("BASE_COST", "PAYER_COVERAGE", "TOTALCOST", "DISPENSES")
METRICS = ("rows", "patients", "mean_base_cost", "payer_coverage", "totalcost", "dispenses")
# Bound input precision so sums remain exact even for a 64-bit row count.
_AMOUNT = re.compile(r"[+-]?(?:[0-9]{1,24}(?:\.[0-9]{0,12})?|\.[0-9]{1,12})")
_COUNT = re.compile(r"[0-9]{1,24}")


@dataclass(frozen=True)
class Measure:
    value: str | int | None
    reason: str | None = None
    missing: int = 0
    invalid: int = 0


Costs = dict[str, dict[str, Measure]]


def _aggregate(group: pd.DataFrame, column: str) -> Measure:
    if column not in group:
        return Measure(None, f"missing column {column}")
    values = group[column].dropna().astype("string").str.strip()
    values = values[values != ""]
    missing = len(group) - len(values)
    pattern = _COUNT if column == "DISPENSES" else _AMOUNT
    invalid = int((~values.str.fullmatch(pattern)).sum())
    if missing or invalid:
        return Measure(None, f"{missing} missing, {invalid} invalid", missing, invalid)
    if column == "DISPENSES":
        return Measure(sum(int(v) for v in values))
    with localcontext() as ctx:
        ctx.prec = 80
        total = sum((Decimal(v) for v in values), Decimal(0))
        if column == "BASE_COST":
            total /= len(group)
            # Preserve small changes while keeping repeating means readable.
            total = total.quantize(Decimal("0.000000000001"))
        return Measure(format(total, "f"))


def aggregate(frame: pd.DataFrame | None, codes: set[str], reason: str | None) -> Costs:
    """Use each selected row once, even for codes shared by multiple definitions."""
    results: Costs = {}
    groups = None if frame is None else frame[frame.CODE.isin(codes)].groupby("CODE")
    for code in sorted(codes):
        if groups is None or code not in groups.groups:
            unavailable = Measure(None, reason or "code absent")
            results[code] = dict.fromkeys(METRICS, unavailable)
            continue
        group = groups.get_group(code)
        patients = group["PATIENT"].astype("string")
        unknown = int((patients.isna() | patients.str.strip().eq("")).sum())
        results[code] = {
            "rows": Measure(len(group)),
            "patients": Measure(None, "missing patient", unknown) if unknown else Measure(int(patients.nunique())),
            **{key: _aggregate(group, column) for key, column in zip(METRICS[2:], COLUMNS, strict=True)},
        }
    return results


def compare_costs(baseline: Costs, candidate: Costs) -> dict[str, Any]:
    """Keep decimal strings outside the standard float-based clinical figures."""
    results = []
    for code, metrics in baseline.items():
        pairs = {}
        for key, left in metrics.items():
            right = candidate[code][key]
            difference: int | str | None = None
            state = "skipped"
            if left.value is not None and right.value is not None:
                with localcontext() as ctx:
                    ctx.prec = 80
                    delta = Decimal(right.value) - Decimal(left.value)
                state = "changed" if delta else "unchanged"
                difference = int(delta) if isinstance(left.value, int) else format(delta, "f")
            pairs[key] = dict(baseline=asdict(left), candidate=asdict(right), difference=difference, state=state)
        results.append({"code": code, "metrics": pairs})
    return {"scope": "all_exported_rows", "results": results}
