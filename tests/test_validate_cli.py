"""Tests for the ``synthea-validate-module`` command line interface."""

from __future__ import annotations

import csv
import json
import subprocess
import sys
from pathlib import Path

import pytest
from csv_tables import write_table

from synthea_quality import __version__
from synthea_quality.schema.tables import tables_by_name
from synthea_quality.validate.cli import EXIT_ERROR, EXIT_OK, main
from synthea_quality.validate.models import load_module
from synthea_quality.validate.render import JSON_NAME, MARKDOWN_NAME

REPOSITORY = Path(__file__).resolve().parents[1]
EXAMPLE = REPOSITORY / "examples" / "myocardial_infarction.json"
CONSOLE_SCRIPT = Path(sys.executable).with_name("synthea-validate-module" + (".exe" if sys.platform == "win32" else ""))
SNOMED = "http://snomed.info/sct"



def dataset(directory: Path) -> Path:
    write_table(
        directory,
        "patients",
        [
            {"Id": "a1", "BIRTHDATE": "1950-01-01", "GENDER": "M"},
            {"Id": "a2", "BIRTHDATE": "1970-01-01", "GENDER": "F"},
        ],
    )
    write_table(directory, "encounters", [{"Id": "e1", "START": "2026-01-01T00:00:00Z"}])
    write_table(
        directory,
        "conditions",
        [{"PATIENT": "a1", "CODE": "401314000", "SYSTEM": SNOMED, "START": "2023-01-01"}],
    )
    return directory


def test_the_example_module_file_is_valid_and_says_its_values_are_illustrative():
    loaded = load_module(EXAMPLE)
    module, (mi,) = loaded.module, loaded.conditions
    assert module.name == "Myocardial infarction"
    assert "myocardial_infarction.json" in module.synthea_modules
    assert mi.acute
    assert {e.measure for e in mi.expected} == {"lifetime", "incidence"}
    assert all(e.source == "illustrative — replace with a cited reference" for e in mi.expected)


def test_writes_both_files_and_summarises(tmp_path, capsys):
    out = tmp_path / "out"
    code = main(
        [str(dataset(tmp_path / "csv")), "--module", str(EXAMPLE), "--output-dir", str(out)]
    )
    assert code == EXIT_OK
    assert (out / MARKDOWN_NAME).read_text("utf-8").startswith(
        "# Module validation: Myocardial infarction"
    )
    data = json.loads((out / JSON_NAME).read_text(encoding="utf-8"))
    assert data["conditions"][0]["prevalence"]["lifetime"]["numerator"] == 1
    printed = capsys.readouterr().out
    assert "Module:     Myocardial infarction" in printed
    assert "Condition:  Myocardial infarction: lifetime 1/2, 1 new case(s)" in printed


def test_the_module_file_is_required(tmp_path):
    with pytest.raises(SystemExit) as raised:
        main([str(dataset(tmp_path))])
    assert raised.value.code == EXIT_ERROR


def test_an_unusable_module_file_is_an_error_without_traceback(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text('{"conditions": []}', encoding="utf-8")
    code = main([str(dataset(tmp_path / "csv")), "--module", str(bad),
                 "--output-dir", str(tmp_path / "o")])
    assert code == EXIT_ERROR
    err = capsys.readouterr().err
    assert "non-empty 'conditions' list" in err and "Traceback" not in err


@pytest.mark.parametrize(
    "arguments",
    [
        ["--window-years", "0"],
        ["--reference-date", "2026-01-01", "--metadata", "m.json"],
        ["--age-bands", "7"],
    ],
)
def test_usage_errors(tmp_path, arguments):
    with pytest.raises(SystemExit) as raised:
        main([str(dataset(tmp_path)), "--module", str(EXAMPLE), *arguments])
    assert raised.value.code == EXIT_ERROR


def test_version(capsys):
    with pytest.raises(SystemExit) as raised:
        main(["--version"])
    assert raised.value.code == 0 and __version__ in capsys.readouterr().out


def test_the_console_script_runs_as_installed(tmp_path):
    if not CONSOLE_SCRIPT.exists():
        pytest.skip("synthea-validate-module is not installed next to this interpreter")
    completed = subprocess.run(
        [str(CONSOLE_SCRIPT), str(dataset(tmp_path / "csv")), "--module", str(EXAMPLE),
         "--output-dir", str(tmp_path / "o")],
        capture_output=True, text=True, check=False,
    )
    assert completed.returncode == EXIT_OK, completed.stderr


def test_the_hypertension_example_with_observations(tmp_path, capsys):
    example = REPOSITORY / "examples" / "hypertension.json"
    out = tmp_path / "out"
    directory = dataset(tmp_path / "csv")
    with (directory / "observations.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=tables_by_name()["observations"].columns)
        writer.writeheader()
        writer.writerow({"DATE": "2026-01-01T00:00:00Z", "PATIENT": "a1", "CODE": "8480-6",
                         "VALUE": "150", "UNITS": "mm[Hg]", "TYPE": "numeric"})
    code = main([str(directory), "--module", str(example), "--output-dir", str(out)])
    assert code == EXIT_OK
    printed = capsys.readouterr().out
    assert "Observation: Systolic blood pressure: 1 patient(s) in mm[Hg]" in printed
    assert (
        "Observation: Diastolic blood pressure: not computed — no row of code 8462-4"
    ) in printed


def test_the_hypertension_example_with_medications(tmp_path, capsys):
    example = REPOSITORY / "examples" / "hypertension.json"
    directory = dataset(tmp_path / "csv")
    # Hypertension active at the 2026-01-01 reference date for a1 and a2, so the
    # cohort has 2 patients. Lisinopril is active for both, Losartan only for a1:
    # Lisinopril 2/2 active and ever, Losartan 1/2 active and ever.
    write_table(
        directory,
        "conditions",
        [
            {"PATIENT": "a1", "CODE": "401314000", "SYSTEM": SNOMED, "START": "2023-01-01"},
            {"PATIENT": "a1", "CODE": "59621000", "SYSTEM": SNOMED, "START": "2015-01-01"},
            {"PATIENT": "a2", "CODE": "59621000", "SYSTEM": SNOMED, "START": "2015-01-01"},
        ],
    )
    with (directory / "medications.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=tables_by_name()["medications"].columns)
        writer.writeheader()
        writer.writerow({"START": "2020-01-01T00:00:00Z", "PATIENT": "a1", "CODE": "314076"})
        writer.writerow({"START": "2020-01-01T00:00:00Z", "PATIENT": "a2", "CODE": "314076"})
        writer.writerow({"START": "2020-01-01T00:00:00Z", "PATIENT": "a1", "CODE": "979485"})
    code = main([str(directory), "--module", str(example), "--output-dir", str(tmp_path / "o")])
    assert code == EXIT_OK
    printed = capsys.readouterr().out
    assert "Medication: Lisinopril: active 2/2, ever 2/2" in printed
    assert "Medication: Losartan: active 1/2, ever 1/2" in printed


def indexed_dataset(directory: Path) -> Path:
    """Two patients with COVID-19: one of them admitted to the ICU and dead."""
    write_table(
        directory,
        "patients",
        [
            {"Id": "a1", "BIRTHDATE": "1950-01-01", "DEATHDATE": "2023-06-01", "GENDER": "M"},
            {"Id": "a2", "BIRTHDATE": "1970-01-01", "GENDER": "F"},
        ],
    )
    write_table(
        directory,
        "conditions",
        [
            {"PATIENT": "a1", "CODE": "840539006", "SYSTEM": SNOMED, "START": "2023-01-01"},
            {"PATIENT": "a2", "CODE": "840539006", "SYSTEM": SNOMED, "START": "2023-02-01"},
        ],
    )
    write_table(
        directory,
        "encounters",
        [{"Id": "e1", "PATIENT": "a1", "CODE": "1505002", "START": "2023-02-01T00:00:00Z"}],
    )
    return directory


def indexed_module(directory: Path, crosses: list[dict]) -> Path:
    """A module file of COVID-19 with an indexed cohort and the given crossings."""
    data = {
        "module": {"name": "COVID-19"},
        "conditions": [{"name": "COVID-19", "codes": ["840539006"]}],
        "index": {"condition": "COVID-19"},
        "outcomes": [
            {"name": "ICU admission", "type": "event", "table": "encounters",
             "codes": ["1505002"]},
            {"name": "Ventilated", "type": "event", "table": "devices", "codes": ["449071006"]},
            {"name": "Death", "type": "death"},
        ],
        "by": crosses,
    }
    path = directory / "module.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_the_console_says_one_stratum(tmp_path, capsys):
    """A value outcome without any value leaves the single stratum of the no value."""
    directory = indexed_dataset(tmp_path / "csv")
    write_table(
        directory,
        "observations",
        [{"PATIENT": "a1", "CODE": "8480-6", "DATE": "2023-02-01T00:00:00Z", "VALUE": "120"}],
    )
    data = {
        "module": {"name": "COVID-19"},
        "conditions": [{"name": "COVID-19", "codes": ["840539006"]}],
        "index": {"condition": "COVID-19"},
        "outcomes": [
            {"name": "Stage group", "type": "value", "code": "21908-9"},
            {"name": "Death", "type": "death"},
        ],
        "by": [{"outcome": "Death", "by": "Stage group"}],
    }
    module = tmp_path / "module.json"
    module.write_text(json.dumps(data), encoding="utf-8")
    code = main([str(directory), "--module", str(module), "--output-dir", str(tmp_path / "o"),
                 "--reference-date", "2026-01-01"])
    assert code == EXIT_OK
    printed = capsys.readouterr().out
    assert "Cross:      Death by Stage group: 1 stratum" in printed


def test_the_console_shows_every_crossing(tmp_path, capsys):
    directory = indexed_dataset(tmp_path / "csv")
    module = indexed_module(
        tmp_path,
        [
            {"outcome": "Death", "by": "ICU admission"},
            {"outcome": "Death", "by": "Ventilated"},
        ],
    )
    code = main([str(directory), "--module", str(module), "--output-dir", str(tmp_path / "o"),
                 "--reference-date", "2026-01-01"])
    assert code == EXIT_OK
    printed = capsys.readouterr().out
    assert "Cross:      Death by ICU admission: 2 strata" in printed
    assert (
        "Cross:      Death by Ventilated: not computed — outcome 'Ventilated' was not "
        "computed: devices.csv is not in the dataset"
    ) in printed
