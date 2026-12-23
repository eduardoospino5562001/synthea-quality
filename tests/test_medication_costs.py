"""Optional cost comparison is independent of the clinical population."""

import json
from decimal import Decimal

import pandas as pd
import pytest
from csv_tables import write_table

from synthea_quality.compare.cli import main
from synthea_quality.medications.costs import aggregate, compare_costs


def record(price="0.10", **changes):
    return {
        "PATIENT": "p1", "CODE": "001", "START": "2023-01-01", "STOP": "",
        "BASE_COST": price, "PAYER_COVERAGE": price, "TOTALCOST": price, "DISPENSES": "1",
    } | changes


def metrics(rows):
    return aggregate(pd.DataFrame(rows), {"001"}, None)["001"]


def test_exact_decimal_sums_and_counts():
    result = metrics([record(), record("0.20"), record("100", CODE="002")])
    assert result["totalcost"].value == "0.30"
    assert result["payer_coverage"].value == "0.30"
    assert Decimal(result["mean_base_cost"].value) == Decimal("0.15")
    assert result["rows"].value == result["dispenses"].value == 2
    assert result["patients"].value == 1


@pytest.mark.parametrize("bad", ["NaN", "inf", "-Infinity", "12x", "1e999", "1,000"])
def test_invalid_or_blank_cell_never_produces_partial_total(bad):
    result = metrics([record(), record(TOTALCOST=bad), record(TOTALCOST=None), record(TOTALCOST=" ")])
    amount = result["totalcost"]
    assert (amount.value, amount.missing, amount.invalid) == (None, 2, 1)
    assert result["payer_coverage"].value == "0.40"


def test_unavailable_is_not_zero():
    frame = pd.DataFrame([record("0", DISPENSES="1.5")]).drop(columns="BASE_COST")
    a = aggregate(frame, {"001", "002"}, None)
    b = aggregate(None, {"001", "002"}, "missing table")
    assert a["001"]["mean_base_cost"].reason == "missing column BASE_COST"
    assert a["001"]["dispenses"].invalid == 1
    assert a["001"]["totalcost"].value == "0"
    assert a["002"]["rows"].reason == "code absent"
    assert b["001"]["totalcost"].reason == "missing table"
    pair = compare_costs(a, b)["results"][0]["metrics"]["totalcost"]
    assert pair["state"] == "skipped" and pair["difference"] is None


def test_costs_opt_in_all_rows_and_same_clinical_json(tmp_path, capsys):
    base, head = tmp_path / "a", tmp_path / "b"
    for directory, price in [(base, "0.10"), (head, "0.30")]:
        write_table(directory, "patients", [
            {"Id": "p1", "BIRTHDATE": "1950-01-01", "DEATHDATE": "2024-01-01"},
        ])
        write_table(directory, "medications", [
            record(price), record(price, START="2027-01-01"), record("999", CODE="999"),
        ])
    profile = tmp_path / "profile.json"
    profile.write_text(json.dumps({"medications": [
        {"name": "A", "codes": ["001"]}, {"name": "B", "codes": ["001", "002"]},
    ]}))
    out = tmp_path / "out"
    args = [str(base), str(head), "--module", str(profile), "--output-dir", str(out),
            "--reference-date", "2026-01-01"]
    assert main(args) == 0
    original = json.loads((out / "synthea_compare.json").read_text(encoding="utf8"))
    assert "medication_costs" not in original
    assert "Medication costs" not in (out / "synthea_compare.md").read_text(encoding="utf8")
    assert main([*args, "--medication-costs"]) == 0
    data = json.loads((out / "synthea_compare.json").read_text(encoding="utf8"))
    costs = data.pop("medication_costs")
    assert costs["scope"] == "all_exported_rows"
    assert [item["code"] for item in costs["results"]] == ["001", "002"]
    item = costs["results"][0]["metrics"]
    assert item["totalcost"]["difference"] == "0.40"
    assert item["rows"]["baseline"]["value"] == 2
    assert item["dispenses"]["state"] == "unchanged"
    assert costs["results"][1]["metrics"]["rows"]["state"] == "skipped"
    data.pop("generated_at")
    original.pop("generated_at")
    assert data == original
    for output in [capsys.readouterr().out, (out / "synthea_compare.md").read_text(encoding="utf8")]:
        assert "all exported rows" in output and "code absent" in output and "totalcost" in output


def test_costs_require_profile_codes(tmp_path, capsys):
    profile = tmp_path / "profile.json"
    profile.write_text('{"conditions":[{"name":"X","codes":["1"]}]}')
    assert main([str(tmp_path)] * 2 + ["--module", str(profile), "--medication-costs"]) == 2
    assert "requires a profile with medications" in capsys.readouterr().err


def test_zero_and_absence_are_different():
    a = aggregate(pd.DataFrame([record("0.00")]), {"001"}, None)
    b = aggregate(pd.DataFrame([record("0.00", CODE="002")]), {"001"}, None)
    pair = compare_costs(a, b)["results"][0]["metrics"]["totalcost"]
    assert pair["baseline"]["value"] == "0.00"
    assert pair["candidate"]["reason"] == "code absent"
    assert pair["state"] == "skipped"


def test_large_decimal_and_negative_adjustment():
    a = metrics([record("12345678901234567890.01"), record("-0.02")])
    assert a["totalcost"].value == "12345678901234567889.99"


def test_scientific_notation_is_invalid_not_misread():
    amount = metrics([record("1.5E2")])["totalcost"]
    assert (amount.value, amount.invalid) == (None, 1)


@pytest.mark.parametrize("patient", [None, "", " "])
def test_missing_patient_only_affects_the_patient_count(patient):
    result = metrics([record(), record(PATIENT=patient)])
    assert (result["patients"].value, result["patients"].missing) == (None, 1)
    assert result["rows"].value == 2 and result["totalcost"].value == "0.20"


def test_differences_that_cancel_out_are_a_known_limit():
    a = aggregate(pd.DataFrame([record("1"), record("3")]), {"001"}, None)
    b = aggregate(pd.DataFrame([record("2"), record("2")]), {"001"}, None)
    assert {m["state"] for m in compare_costs(a, b)["results"][0]["metrics"].values()} == {"unchanged"}
