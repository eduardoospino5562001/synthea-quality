"""Profile-only patient consistency checks and both render paths."""

import json

import pandas as pd
import pytest
from csv_tables import write_table

from synthea_quality.checks.relationships import CATEGORIES, Rule, evaluate, load_rules
from synthea_quality.compare.cli import main as compare
from synthea_quality.prevalence.definitions import DefinitionError
from synthea_quality.validate.cli import main as validate
from synthea_quality.validate.models import load_module

RULE = Rule("Insulin", "medications", ("001", "002"), ("D", "E"))
SPEC = dict(name="Insulin", table="medications", codes=["001", "002"], required_codes=["D", "E"])


def frame(rows):
    return pd.DataFrame(rows, columns=["PATIENT", "CODE", "START"])


def test_first_event_and_earliest_diagnosis_across_codes():
    diagnoses = frame([
        ("a", "D", "2025-01-03"), ("a", "E", "2025-01-02"), ("b", "D", "2025-01-03"),
        ("c", "OTHER", "2025-01-01"), ("d", "D", "bad"), ("e", "D", "2025-01-01"),
        ("f", "D", "2025-01-01"), ("g", "D", None), ("g", "D", "2025-01-03"),
    ])
    events = frame([
        ("a", "001", "2025-01-02T23:59:59Z"), ("b", "002", "2025-01-04"),
        ("b", "001", "2025-01-02"), ("b", "001", "2025-01-02"),
        ("c", "001", "2025-01-02"), ("d", "002", "2025-01-02"),
        ("e", "001", "2025-02-30"), ("e", "001", "2025-01-03"),
        ("f", "001", "2025-01-02"), ("g", "001", "2025-01-02"), ("x", "OTHER", None),
    ])
    expected = dict(prior_or_same_day=2, later_only=1, absent_from_export=1, invalid_date=3)
    assert evaluate(RULE, diagnoses, events).counts == expected
    assert evaluate(RULE, diagnoses.iloc[::-1], events.iloc[::-1]).counts == expected


def test_empty_and_unidentified_rows():
    assert evaluate(RULE, frame([]), frame([])).counts == dict.fromkeys(CATEGORIES, 0)
    assert evaluate(RULE, frame([]), frame([(None, "001", "2020-01-01")])).counts is None
    assert evaluate(RULE, frame([]), frame([("a", "001", None)])).counts["invalid_date"] == 1


@pytest.mark.parametrize("value", [
    [], None, "x", [None], [SPEC, SPEC], [SPEC | {"name": " "}], [SPEC | {"table": "observations"}],
    [SPEC | {"codes": []}], [SPEC | {"required_codes": [1]}], [SPEC | {"codes": [" "]}],
    [SPEC | {"other": 1}], [{"name": "Bad"}], [SPEC | {"required_codes": ["SNOMED-CT|D"]}],
])
def test_bad_rules(value):
    with pytest.raises(DefinitionError, match="required_diagnoses"):
        load_rules({"required_diagnoses": value})


def test_both_commands_and_missing_table(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    path = tmp_path / "rules.json"
    renal = dict(name="Renal", table="conditions", codes=["R"], required_codes=["D"])
    path.write_text(json.dumps({"required_diagnoses": [SPEC, renal]}))
    for folder in (a, b):
        write_table(folder, "patients", [{"Id": "p1", "BIRTHDATE": "1960-01-01"}])
        write_table(folder, "conditions", [
            {"PATIENT": "p1", "CODE": "R", "SYSTEM": "SNOMED-CT", "DESCRIPTION": "Renal", "START": "2024-01-01"}
        ])
    write_table(a, "medications", [{"PATIENT": "p1", "CODE": "001", "START": "2024-01-01"}],
                columns=["PATIENT", "CODE", "START"])
    args = ["--module", str(path), "--reference-date", "2026-01-01", "--output-dir", str(tmp_path)]
    assert validate([str(a), *args]) == 0
    first = json.loads((tmp_path / "synthea_module_validation.json").read_text(encoding="utf8"))
    assert first["required_diagnoses"]["rules"][0]["counts"]["absent_from_export"] == 1
    assert validate([str(b), *args]) == 0
    report = json.loads((tmp_path / "synthea_module_validation.json").read_text(encoding="utf8"))
    med, condition = report["required_diagnoses"]["rules"]
    assert med["state"] == "skipped" and "medications.csv" in med["reason"]
    assert condition["counts"]["absent_from_export"] == 1
    assert compare([str(a), str(b), *args]) == 0
    result = json.loads((tmp_path / "synthea_compare.json").read_text(encoding="utf8"))
    pairs = [r for r in result["comparisons"] if r["key"]["block"] == "required_diagnoses"]
    assert len(pairs) == 8
    assert sum(r["state"] == "skipped" for r in pairs) == 4
    for name in ("synthea_module_validation", "synthea_compare"):
        text = (tmp_path / (name + ".md")).read_text(encoding="utf8")
        assert "truncated export" in text and "medications.csv" in text


def test_missing_start_column(tmp_path):
    path = tmp_path / "rules.json"
    path.write_text(json.dumps({"required_diagnoses": [SPEC]}))
    write_table(tmp_path, "conditions", [], columns=["CODE", "PATIENT"])
    write_table(tmp_path, "medications", [])
    assert validate([str(tmp_path), "--module", str(path), "--output-dir", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "synthea_module_validation.json").read_text(encoding="utf8"))
    rule = data["required_diagnoses"]["rules"][0]
    assert "START" in rule["reason"] and rule["counts"] is None


def test_opt_in_only_and_unchanged_counts_visible(tmp_path):
    profile = tmp_path / "profile.json"
    standard = {"conditions": [{"name": "Diagnosis", "codes": ["D"]}]}
    write_table(tmp_path, "patients", [{"Id": "p1", "BIRTHDATE": "1950-01-01"}])
    write_table(tmp_path, "conditions", [
        {"PATIENT": "p1", "CODE": "D", "START": "2020-01-01", "SYSTEM": "SNOMED-CT", "DESCRIPTION": "D"},
    ])
    write_table(tmp_path, "medications", [{"PATIENT": "p1", "CODE": "001", "START": "2020-01-01"}])
    args = ["--module", str(profile), "--reference-date", "2026-01-01", "--output-dir", str(tmp_path)]
    for enabled in [False, True]:
        profile.write_text(json.dumps(standard | ({"required_diagnoses": [SPEC]} if enabled else {})))
        assert validate([str(tmp_path), *args]) == 0
        assert compare([str(tmp_path), str(tmp_path), *args]) == 0
        for name in ("synthea_module_validation", "synthea_compare"):
            data = json.loads((tmp_path / (name + ".json")).read_text(encoding="utf8"))
            md = (tmp_path / (name + ".md")).read_text(encoding="utf8")
            assert ("required_diagnoses" in data) == enabled
            assert ("## Required diagnoses" in md) == enabled
        if enabled:
            assert "prior_or_same_day" in md and "absent_from_export" in md


@pytest.mark.parametrize("diagnosis, expected", [
    ("2025-01-02", "prior_or_same_day"),
    ("2025-01-02T23:59:59Z", "prior_or_same_day"),  # same UTC day, later hour
    ("2025-01-03T00:00:00Z", "later_only"),
    ("2025-01-02T10:00:00+02:00", "invalid_date"),  # not a UTC timestamp
])
def test_the_day_decides(diagnosis, expected):
    counts = evaluate(RULE, frame([("a", "D", diagnosis)]), frame([("a", "001", "2025-01-02T08:00:00Z")])).counts
    assert counts == dict.fromkeys(CATEGORIES, 0) | {expected: 1}


def test_unidentified_diagnosis_skips_the_rule():
    result = evaluate(RULE, frame([(" ", "D", "2020-01-01")]), frame([("a", "001", "2020-01-01")]))
    assert result.counts is None and "conditions" in result.reason


@pytest.mark.parametrize("key, intended", [
    ("required_diagnosis", "required_diagnoses"), ("condition", "conditions"), ("Medications", "medications"),
    ("REQUIRED_DIAGNOSES", "required_diagnoses"),
])
def test_misspelled_block_is_an_error(tmp_path, key, intended):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps({"conditions": [{"name": "A", "codes": ["1"]}], key: [SPEC]}))
    with pytest.raises(DefinitionError, match=f"did you mean '{intended}'"):
        load_module(path)


def test_unrelated_extra_key_is_still_allowed(tmp_path):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps({"_comment": "x", "conditions": [{"name": "A", "codes": ["1"]}]}))
    assert load_module(path).required_diagnoses == ()
