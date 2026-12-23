"""Only the known observations header variant is compatible."""

import pytest
from csv_tables import write_table

from synthea_quality.loader import load_table, read_header
from synthea_quality.observations.build import build_observations
from synthea_quality.observations.definitions import ObservationDefinition
from synthea_quality.reporting.build import build_report
from synthea_quality.reporting.markdown import render_markdown
from synthea_quality.schema.contract import CURRENT_CONTRACT, ContractStatus, MatchKind

ORIGINAL = CURRENT_CONTRACT.table("observations").columns
EXTENDED = (*ORIGINAL[:4], "SYSTEM", *ORIGINAL[4:])


def test_exact_and_extended():
    assert CURRENT_CONTRACT.match_header("observations", ORIGINAL).is_exact
    match = CURRENT_CONTRACT.match_header("observations", EXTENDED)
    assert match.is_compatible and not match.is_exact
    assert match.kind is MatchKind.KNOWN_EXTENSION
    assert "SYSTEM" in match.describe()
    assert not CURRENT_CONTRACT.match_header("conditions", EXTENDED).is_compatible


@pytest.mark.parametrize("columns", [
    (*EXTENDED, "EXTRA"), (*ORIGINAL, "OTHER"), (*ORIGINAL, "SYSTEM"),
    (*EXTENDED[:5], *EXTENDED[6:]), (*EXTENDED, "SYSTEM"), (*EXTENDED, "CODE"),
    ("PATIENT", "DATE", *EXTENDED[2:]),
])
def test_malformed_headers_remain_incompatible(tmp_path, columns):
    write_table(tmp_path, "patients", [])
    write_table(tmp_path, "observations", [], columns)
    result = build_report(tmp_path)
    assert result.contract_status == ContractStatus.INCOMPATIBLE
    assert result.contract_findings
    assert bool(result.load_errors) == (len(set(columns)) != len(columns))


def test_extension_preserves_checks_and_values(tmp_path):
    row = {"DATE": "2020-01-01", "CODE": "001", "VALUE": "0.10", "PATIENT": "p"}
    write_table(tmp_path, "observations", [row])
    old = build_report(tmp_path)
    path = write_table(tmp_path, "observations", [dict(row, SYSTEM="LOINC")], EXTENDED)
    new = build_report(tmp_path)
    assert read_header(path) == EXTENDED
    frame = load_table(path).frame
    assert frame.loc[0, ["SYSTEM", "CODE", "VALUE"]].tolist() == ["LOINC", "001", "0.10"]
    assert new.contract_status == ContractStatus.COMPATIBLE
    assert new.tables[0].schema_match and not new.contract_findings
    assert "recognized SYSTEM" in render_markdown(new)
    assert len(new.checks) == len(old.checks)
    assert not new.load_errors
    with path.open("a") as handle:
        handle.write("too,short\n")
    broken = build_report(tmp_path)
    assert any(check.check_id.startswith("structure.") for check in broken.checks)


@pytest.mark.parametrize("table, columns", [
    ("observations", (*ORIGINAL[:4], "system", *ORIGINAL[4:])),
    ("observations", (*ORIGINAL[:3], "SYSTEM", *ORIGINAL[3:])),
    ("observations", (*EXTENDED[:-1],)),
    ("medications", (*CURRENT_CONTRACT.table("medications").columns, "SYSTEM")),
])
def test_near_misses_are_not_the_extension(table, columns):
    assert not CURRENT_CONTRACT.match_header(table, columns).is_compatible


def observation_report(folder, rows, columns):
    write_table(folder, "patients", [{"Id": "p", "BIRTHDATE": "1950-01-01"}, {"Id": "q", "BIRTHDATE": "1960-01-01"}])
    write_table(folder, "observations", rows, columns)
    return build_observations(
        folder, observations=[ObservationDefinition("1")], reference_date="2026-01-01", generated_at="x"
    )


def test_one_code_under_two_systems_is_reported(tmp_path):
    base = {"DATE": "2020-01-01T00:00:00Z", "CODE": "1", "UNITS": "mg", "TYPE": "numeric"}
    rows = [base | {"PATIENT": "p", "VALUE": "10", "SYSTEM": "LOINC"},
            base | {"PATIENT": "q", "VALUE": "30", "SYSTEM": "SNOMED-CT"}]
    mixed = observation_report(tmp_path / "mixed", rows, EXTENDED)
    (result,) = mixed.observations
    assert result.groups[0].summary.n == 2
    (note,) = [n for n in result.notes if "SYSTEM" in n]
    assert "LOINC 1, SNOMED-CT 1" in note
    assert any("more than one SYSTEM" in n for n in mixed.general.notes)

    # One system, or none, gives exactly the report of the original header.
    single = observation_report(tmp_path / "single", [r | {"SYSTEM": "LOINC"} for r in rows], EXTENDED)
    plain = [{k: v for k, v in r.items() if k != "SYSTEM"} for r in rows]
    without = observation_report(tmp_path / "without", plain, ORIGINAL)
    assert single.observations == without.observations and single.general == without.general
    assert not any("SYSTEM" in n for n in single.general.notes)
