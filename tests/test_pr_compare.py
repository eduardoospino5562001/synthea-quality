"""Use fake builds but the real comparison CLI to check the shell contract."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from csv_tables import write_table

REPOSITORY = Path(__file__).resolve().parents[1]
SCRIPT = REPOSITORY / "scripts" / "pr_compare.sh"
EXAMPLE = REPOSITORY / "examples" / "myocardial_infarction.json"

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="pr_compare.sh needs bash")


def fake_build(directory: Path, *, fail: bool = False, metadata: bool = True) -> Path:
    """Export a small fixed dataset so tests need neither Java nor Gradle."""
    directory.mkdir()
    source = directory / "dataset"
    write_table(source, "patients", [
        {"Id": "a1", "BIRTHDATE": "1950-01-01", "GENDER": "M"},
        {"Id": "a2", "BIRTHDATE": "1970-01-01", "GENDER": "F"},
    ])
    write_table(source, "encounters", [{"Id": "e1", "START": "2026-01-01T00:00:00Z"}])
    write_table(source, "conditions", [{
        "PATIENT": "a1", "CODE": "401314000", "SYSTEM": "http://snomed.info/sct",
        "START": "2023-01-01",
    }])
    executable = directory / "run_synthea"
    executable.write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n"
        + ("export FAKE_SYNTHEA_FAIL=1\n" if fail else "")
        + 'BUILD="$(cd "$(dirname "$0")" && pwd)"\n'
        'printf "%s\\n" "$@" > "$BUILD/args.txt"\n'
        'printf "%s\\n" "${TZ-}" > "$BUILD/tz.txt"\n'
        '[ "${FAKE_SYNTHEA_FAIL:-0}" != 1 ] || exit 1\n'
        'out=""\ncsv=false\n'
        'for arg in "$@"; do\n'
        '  case "$arg" in\n'
        '    --exporter.baseDirectory=*) out="${arg#*=}" ;;\n'
        '    --exporter.csv.export=true) csv=true ;;\n'
        '  esac\ndone\n'
        '[ "$csv" = true ] || exit 1\n'
        'mkdir -p "$out/csv"\n'
        'cp "$BUILD/dataset/"*.csv "$out/csv/"\n'
        + ('mkdir -p "$out/metadata"\n'
            'printf \'{"referenceTime": "20260101", "endTime": "20260101"}\\n\' > "$out/metadata/run.json"\n'
           if metadata else ""),
        encoding="utf-8",
    )
    executable.chmod(0o755)
    return directory


@pytest.fixture
def comparison(tmp_path: Path) -> list[str]:
    """Keep build paths with spaces to exercise shell argument quoting."""
    base = fake_build(tmp_path / "base build")
    pr = fake_build(tmp_path / "pr build")
    return [str(base), str(pr), str(EXAMPLE), "7", "1000", str(tmp_path / "output"), "20260101"]


def run_script(arguments: list[str]) -> subprocess.CompletedProcess[str]:
    """Use pytest's CLI environment and isolate fake build failure flags."""
    environment = os.environ.copy()
    environment.pop("FAKE_SYNTHEA_FAIL", None)
    environment["PATH"] = (
        f"{Path(sys.executable).parent}{os.pathsep}{environment.get('PATH', '')}"
    )
    return subprocess.run(
        ["bash", str(SCRIPT), *arguments], capture_output=True, text=True,
        check=False, env=environment,
    )


def test_passes_seed_population_and_csv_flags(comparison: list[str]) -> None:
    """Both sides must receive identical generation settings."""
    result = run_script(comparison)
    assert result.returncode == 0, result.stderr
    # The script passes the physical path as bash spells it: /tmp/... in Git Bash, not C:\...
    output = subprocess.run(
        ["bash", "-c", 'cd "$1" && pwd -P', "bash", comparison[5]],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    for build, side in zip(comparison[:2], ("base", "pr"), strict=True):
        assert (Path(build) / "args.txt").read_text().splitlines() == [
            "-s", "7", "-cs", "7", "-p", "1000", "-r", "20260101", "-e", "20260101",
            "--exporter.csv.export=true",
            f"--exporter.baseDirectory={output}/{side}/",
        ]


def test_pins_timezone_for_both_builds(
    comparison: list[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Override the caller's time zone for both generator processes."""
    monkeypatch.setenv("TZ", "America/Bogota")
    result = run_script(comparison)
    assert result.returncode == 0, result.stderr
    assert {
        side: (Path(build) / "tz.txt").read_text(encoding="utf-8").strip()
        for side, build in zip(("base", "pr"), comparison[:2], strict=True)
    } == {"base": "UTC", "pr": "UTC"}


def test_passes_reference_and_end_dates_to_both_builds(comparison: list[str]) -> None:
    """Pin both clocks to the supplied date rather than the current day."""
    comparison[6] = "20261231"
    result = run_script(comparison)
    assert result.returncode == 0, result.stderr
    for build in comparison[:2]:
        arguments = (Path(build) / "args.txt").read_text().splitlines()
        for flag in ("-r", "-e"):
            assert arguments.count(flag) == 1
            assert arguments[arguments.index(flag) + 1] == comparison[6]


def test_writes_both_report_files(comparison: list[str]) -> None:
    """Successful comparison must leave both promised report formats."""
    result = run_script(comparison)
    assert result.returncode == 0, result.stderr
    for name in ("synthea_compare.md", "synthea_compare.json"):
        assert (Path(comparison[5]) / name).is_file()


def test_wrong_number_of_arguments_is_exit_1(comparison: list[str]) -> None:
    """Usage errors must be distinct from generation failures."""
    assert run_script(comparison[:5]).returncode == 1


def test_missing_reference_date_is_exit_1(comparison: list[str]) -> None:
    """Reject the old six-argument invocation without creating its output."""
    result = run_script(comparison[:6])
    assert result.returncode == 1
    assert "Expected seven arguments" in result.stderr
    assert not Path(comparison[5]).exists()


@pytest.mark.parametrize("reference_date", ["2026-01-01", "2026011", "abcdefgh"])
def test_invalid_reference_date_is_exit_1(comparison: list[str], reference_date: str) -> None:
    """Reject malformed dates before creating the output directory."""
    comparison[6] = reference_date
    result = run_script(comparison)
    assert result.returncode == 1
    assert "REFERENCE_DATE must use yyyyMMdd format" in result.stderr
    assert not Path(comparison[5]).exists()


def test_non_empty_out_dir_is_exit_1(comparison: list[str]) -> None:
    """Even hidden files must prevent reuse of an output directory."""
    output = Path(comparison[5])
    output.mkdir()
    (output / ".keep").write_text("keep", encoding="utf-8")
    assert run_script(comparison).returncode == 1


def test_out_dir_with_missing_parent_is_exit_1(comparison: list[str], tmp_path: Path) -> None:
    """Reject a missing parent without creating anything outside OUT_DIR."""
    parent = tmp_path / "missing"
    comparison[5] = str(parent / "out")
    result = run_script(comparison)
    assert result.returncode == 1
    assert "its parent must exist" in result.stderr
    assert not parent.exists()


def test_existing_empty_out_dir_is_accepted(comparison: list[str]) -> None:
    """Creating only OUT_DIR must not reject an already empty directory."""
    Path(comparison[5]).mkdir()
    result = run_script(comparison)
    assert result.returncode == 0, result.stderr


def test_out_dir_that_is_a_file_is_exit_1(comparison: list[str]) -> None:
    """Reject a file as an output directory before running either build."""
    output = Path(comparison[5])
    output.touch()
    result = run_script(comparison)
    assert result.returncode == 1
    assert "OUT_DIR must be a directory" in result.stderr
    assert output.is_file()


@pytest.mark.parametrize(("argument", "index", "value"), [
    ("SEED", 3, "abc"), ("SEED", 3, "0"),
    ("POPULATION", 4, "abc"), ("POPULATION", 4, "0"), ("POPULATION", 4, " 5"),
])
def test_integer_arguments_must_be_positive(
    comparison: list[str], argument: str, index: int, value: str,
) -> None:
    """Reject invalid seeds and populations before generating anything."""
    comparison[index] = value
    result = run_script(comparison)
    assert result.returncode == 1
    assert f"{argument} must be a positive integer" in result.stderr


def test_synthea_failure_on_pr_side_is_exit_2(comparison: list[str], tmp_path: Path) -> None:
    """Identify which generator failed without attempting comparison."""
    comparison[1] = str(fake_build(tmp_path / "failing pr", fail=True))
    result = run_script(comparison)
    assert result.returncode == 2
    assert "pr" in result.stdout + result.stderr


def test_missing_metadata_is_exit_2(comparison: list[str], tmp_path: Path) -> None:
    """Do not silently fall back to an approximate reference date."""
    comparison[0] = str(fake_build(tmp_path / "no metadata", metadata=False))
    assert run_script(comparison).returncode == 2


def test_compare_failure_is_exit_3(comparison: list[str], tmp_path: Path) -> None:
    """Distinguish comparison errors from generator errors."""
    module = tmp_path / "invalid.json"
    module.write_text("{", encoding="utf-8")
    comparison[2] = str(module)
    result = run_script(comparison)
    assert result.returncode == 3
    assert result.stderr
