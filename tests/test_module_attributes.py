"""The experimental scan has no dependency on the data quality CLI."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_module_attributes.py"


def invoke(root, *args):
    return subprocess.run([sys.executable, str(SCRIPT), str(root), *args], capture_output=True, text=True)


def test_cross_file_nested_counter_and_reasons(tmp_path):
    child = tmp_path / "child"
    child.mkdir()
    (child / "write.json").write_text(json.dumps({"states": {
        "History": {"type": "ConditionOnset", "assign_to_attribute": "history"},
        "Set": {"type": "SetAttribute", "attribute": "flag", "value": False},
        "Add": {"type": "Counter", "attribute": "days", "action": "increment"},
    }}))
    states = {
        "Procedure": {"reason": "history"},
        "Local": {"reason": "Procedure"},
        "Check": {"conditional_transition": [{"condition": {"condition_type": "And", "conditions": [
            {"condition_type": "Attribute", "attribute": name} for name in ("flag", "days", "typo")
        ]}}]},
        "B": {"reason": "misspelled"},
        "A": {"reason": "misspelled"},
        "Literal": {"remarks": "missing", "reason": {"code": "123"}},
    }
    path = tmp_path / "read.json"
    path.write_text(json.dumps({"states": states}))
    result = invoke(tmp_path, "--json")
    assert result.returncode == 0
    data = json.loads(result.stdout)
    assert (data["modules"], data["unresolved"], data["distinct_names"]) == (2, 3, 2)
    assert [(r["state"], r["attribute"]) for r in data["findings"]] == [
        ("A", "misspelled"), ("B", "misspelled"), ("Check", "typo")
    ]
    path.write_text(json.dumps({"states": dict(reversed(states.items()))}))
    assert invoke(tmp_path, "--json").stdout == result.stdout
    assert "read.json | Check | attribute | typo" in invoke(tmp_path).stdout


@pytest.mark.parametrize("text", ["{", "[]", "{}", '{"states":{"bad":false}}'])
def test_invalid_input_reports_file(tmp_path, text):
    (tmp_path / "broken.json").write_text(text)
    result = invoke(tmp_path, "--json")
    assert result.returncode == 2
    assert "broken.json" in result.stderr and not result.stdout


def test_no_modules(tmp_path):
    assert invoke(tmp_path).returncode == 2
    assert invoke(tmp_path / "missing").returncode == 2


def write_module(root, name, **states):
    path = root / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"states": states}))


def condition(name):
    return {"conditional_transition": [{"condition": {"condition_type": "Attribute", "attribute": name}}]}


def report(root, *args):
    result = invoke(root, "--json", *args)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def names(data, block="findings"):
    return [(r["file"], r["field"], r["attribute"]) for r in data[block]]


def test_every_way_of_reading_an_attribute(tmp_path):
    write_module(
        tmp_path, "m",
        End={"type": "ConditionEnd", "referenced_by_attribute": "ended"},
        Copy={"type": "SetAttribute", "attribute": "target", "value_attribute": "origin"},
        Observe={"type": "MultiObservation", "observations": [{"category": "x", "attribute": "measured"}]},
        Check=condition("target"),
        Table={"lookup_table_transition": [
            {"transition": "A", "lookup_table_name": "t.csv"}, {"transition": "B", "lookup_table_name": "t.csv"},
        ]},
        Split={"distributed_transition": [{"transition": "A", "distribution": {"attribute": "odds", "default": 0.5}}]},
    )
    tables = tmp_path / "lookup_tables"
    tables.mkdir()
    (tables / "t.csv").write_text("age,Time,stage,A,B\n1-2,,x,0.5,0.5\n", encoding="utf-8-sig")
    data = report(tmp_path)
    assert names(data) == [
        ("m.json", "value_attribute", "origin"),
        ("m.json", "referenced_by_attribute", "ended"),
        ("m.json", "attribute", "measured"),
        ("m.json", "lookup table t.csv", "stage"),
    ]
    assert names(data, "with_default") == [("m.json", "distribution", "odds")]
    assert data["missing_tables"] == []
    (tables / "t.csv").unlink()
    assert report(tmp_path)["missing_tables"] == ["t.csv"]


@pytest.mark.parametrize("value, unresolved", [
    ({}, 1), ({"value": None}, 1), ({"value": False}, 0), ({"value": 0}, 0), ({"distribution": {"kind": "EXACT"}}, 0),
])
def test_clearing_an_attribute_is_not_assigning_it(tmp_path, value, unresolved):
    write_module(tmp_path, "m", Set={"type": "SetAttribute", "attribute": "flag"} | value, Check=condition("flag"))
    assert report(tmp_path)["unresolved"] == unresolved


def test_sampled_data_and_chart_axis_are_reads(tmp_path):
    write_module(
        tmp_path, "m",
        Sample={"type": "Observation", "sampled_data": {"attributes": ["set", "wave"]}},
        Set={"type": "SetAttribute", "attribute": "set", "series_data": "1 2"},
        Timed={"type": "DiagnosticReport", "chart": {"axis_attribute_x": "Time", "series": []}},
        Chart={"type": "DiagnosticReport", "chart": {"axis_attribute_x": "pressure", "series": []}},
    )
    assert names(report(tmp_path)) == [
        ("m.json", "axis_attribute_x", "pressure"), ("m.json", "sampled_data", "wave"),
    ]


def test_java_comments_are_not_assignments(tmp_path):
    modules, java = tmp_path / "modules", tmp_path / "java"
    reads = ("trailing", "block", "url", "quote", "after")
    write_module(modules, "m", **{name: condition(name) for name in reads})
    java.mkdir()
    (java / "A.java").write_text('''
        int a = 1; // person.attributes.put("trailing", 1);
        /*
        person.attributes.put("block", 1);
        */
        String u = "http://example.org"; person.attributes.put("url", 1);
        char q = \'"\'; person.attributes.put("quote", 1); // "
        /* note */ person.attributes.put("after", 1);
    ''')
    data = report(modules, "--java-source", str(java))
    assert [r["attribute"] for r in data["findings"]] == ["block", "trailing"]


def test_physiology_output_is_an_assignment(tmp_path):
    write_module(
        tmp_path, "m",
        Run={"type": "Physiology", "outputs": [{"from_list": "zf", "to": "ecg", "type": "Attribute"}]},
        Check=condition("ecg"),
    )
    assert report(tmp_path)["unresolved"] == 0


def test_reason_sees_called_submodules_but_not_the_caller(tmp_path):
    write_module(tmp_path, "parent", Onset={"type": "ConditionOnset"},
                 Call={"type": "CallSubmodule", "submodule": "sub/child"},
                 Treat={"type": "Procedure", "reason": "Deep"})
    write_module(tmp_path, "sub/child", Call={"type": "CallSubmodule", "submodule": "sub/grandchild"},
                 Back={"type": "Procedure", "reason": "Onset"})
    # A cycle of submodules must not hang the scan.
    write_module(tmp_path, "sub/grandchild", Deep={"type": "ConditionOnset"},
                 Call={"type": "CallSubmodule", "submodule": "sub/child"})
    write_module(tmp_path, "stranger", Treat={"type": "Procedure", "reason": "Deep"})
    assert names(report(tmp_path)) == [
        ("stranger.json", "reason", "Deep"), ("sub/child.json", "reason", "Onset"),
    ]


def test_the_same_misspelling_on_both_sides_is_a_known_limit(tmp_path):
    write_module(tmp_path, "m", Set={"type": "SetAttribute", "attribute": "tpyo", "value": 1}, Check=condition("tpyo"))
    assert report(tmp_path)["unresolved"] == 0


def test_java_assignments(tmp_path):
    modules, java = tmp_path / "modules", tmp_path / "java"
    reads = ["literal", "own", "qualified", "looped", "case", "Case", "commented", "exported", "clinician", "computed"]
    write_module(modules, "m", **{f"S{i}": condition(name) for i, name in enumerate(reads)})
    (java / "export").mkdir(parents=True)
    (java / "Person.java").write_text('''
        public static final String QUALIFIED = "qualified";
        public static final String LOOPED = "looped";
        public static final String CASE = "case";
        public static final String CLINICIAN = "clinician";
        public static final String COMPUTED = "computed";
    ''')
    (java / "Life.java").write_text('''
        public static final String OWN = "own";
        // person.attributes.put("commented", 1);
        person.attributes.put("literal", 1); attributes.put(OWN, 2);
        demographicsOutput.put(Person.QUALIFIED, 3);
        person.attributes.put(
            Person.CASE, 4);
        clinician.attributes.put(Person.CLINICIAN, 5);
        person.attributes.put(Person.COMPUTED + "Decade", 6);
        person.attributes.get("Case");
        String[] keys = { Person.LOOPED, "other" };
        for (String key : keys) { person.attributes.put(key, 7); }
    ''')
    (java / "export" / "Csv.java").write_text('person.attributes.put("exported", 1);')
    plain = report(modules)
    assert plain["unresolved"] == 10 and plain["assigned_by_java"] is None
    data = report(modules, "--java-source", str(java))
    found = sorted(r["attribute"] for r in data["findings"])
    assert found == ["Case", "clinician", "commented", "computed", "exported"]
    assert data["assigned_by_java"] == 5
    assert "5 other references are assigned only by Java" in invoke(modules, "--java-source", str(java)).stdout
    for bad in (tmp_path / "missing", modules):
        assert invoke(modules, "--java-source", str(bad)).returncode == 2
