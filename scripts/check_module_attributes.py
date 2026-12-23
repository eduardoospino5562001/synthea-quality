"""Experimental static scan of Synthea modules: attributes read that nothing assigns.

With ``--java-source`` the names that Synthea's Java code assigns are recognized too.
No inference about execution order or reachability.
"""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

#: Lookup table columns that the engine computes instead of reading as attributes.
COMPUTED_COLUMNS = ("age", "time")
#: Fields, besides ``attribute`` and ``reason``, whose text is the name of an attribute.
REFERENCE_FIELDS = ("referenced_by_attribute", "value_attribute")
#: Without any of these, ``SetAttribute`` clears the attribute instead of assigning it.
VALUE_FIELDS = ("value", "value_code", "value_attribute", "range", "distribution", "expression", "series_data")

_CONSTANT = re.compile(r'\bstatic\s+final\s+String\s+(\w+)\s*=\s*"([^"]*)"\s*;')
# ``person.attributes.put(KEY,`` and the demographics copied to every person. The key
# is a literal or a constant; a computed key (``KEY + "x"``) names something else.
_JAVA_WRITE = re.compile(
    r'(?:(\w+)\.)?\b(?:attributes|demoAttributes|demographicsOutput)\.put\(\s*'
    r'(?:"([^"]*)"|(?:(\w+)\.)?(\w+))\s*,'
)
#: Attributes of these objects are not the patient's.
_OTHER_OWNERS = ("clinician", "provider")
_ARRAY = re.compile(r"\bString\[\]\s+(\w+)\s*=\s*\{([^}]*)\}")
_LOOP = re.compile(r"\bfor\s*\(\s*(?:final\s+)?String\s+(\w+)\s*:\s*(\w+)\s*\)")
_KEY = re.compile(r'"([^"]*)"|(?:(\w+)\.)?(\w+)')
# Strings are matched first, so that ``"http://..."`` does not start a comment.
_STRING_OR_COMMENT = re.compile(
    r'("(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\')|//[^\n]*|/\*.*?\*/', re.DOTALL
)


def objects(value: Any) -> Iterator[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def load_modules(root: Path) -> dict[str, dict[str, Any]]:
    """The states of every module, keyed by its path without the suffix, as submodules are named."""
    if not root.is_dir():
        raise ValueError(f"Expected a modules directory: {root}")
    modules = {}
    for path in sorted(root.rglob("*.json")):
        relative = path.relative_to(root).as_posix()
        try:
            module = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            raise ValueError(f"{relative}: {exc}") from exc
        if not isinstance(module, dict) or not isinstance(module.get("states"), dict):
            raise ValueError(f"{relative}: expected a module with a states object")
        for name, state in module["states"].items():
            if not isinstance(state, dict):
                raise ValueError(f"{relative}: invalid state {name}")
        modules[relative.removesuffix(".json")] = module["states"]
    if not modules:
        raise ValueError(f"No JSON modules in {root}")
    return modules


def visible_states(modules: dict[str, dict[str, Any]], name: str) -> set[str]:
    """States a ``reason`` of ``name`` can refer to: its own and those of its submodules.

    The engine adds the history of a completed submodule to the module that called it.
    A submodule does not see the states of its caller.
    """
    states: set[str] = set()
    seen: set[str] = set()
    pending = [name]
    while pending:
        current = pending.pop()
        if current in seen or current not in modules:
            continue
        seen.add(current)
        states.update(modules[current])
        for state in modules[current].values():
            if state.get("type") == "CallSubmodule" and isinstance(state.get("submodule"), str):
                pending.append(state["submodule"])
    return states


def without_comments(text: str) -> str:
    return _STRING_OR_COMMENT.sub(lambda match: match[1] or " ", text)


def java_writes(source: Path) -> set[str]:
    """Patient attributes assigned by Java, except by exporters, which run after the modules."""
    if not source.is_dir():
        raise ValueError(f"Expected a Java source directory: {source}")
    files = {
        path: without_comments(path.read_text(encoding="utf-8", errors="replace"))
        for path in sorted(source.rglob("*.java"))
        if "export" not in path.relative_to(source).parts
    }
    if not files:
        raise ValueError(f"No Java files in {source}")
    constants = {
        (path.stem, name): value for path, text in files.items() for name, value in _CONSTANT.findall(text)
    }
    names: set[str | None] = set()
    for path, text in files.items():
        def resolve(literal: str, class_name: str, constant: str, stem: str = path.stem) -> str | None:
            return literal or constants.get((class_name or stem, constant))

        # ``for (String key : KEYS)`` over an array of names in the same file.
        arrays = {name: _KEY.findall(body) for name, body in _ARRAY.findall(text)}
        loops = {variable: arrays[array] for variable, array in _LOOP.findall(text) if array in arrays}
        for owner, *key in _JAVA_WRITE.findall(text):
            if owner not in _OTHER_OWNERS:
                literal, class_name, constant = key
                looped = [] if literal or class_name else loops.get(constant, [])
                names.update(resolve(*item) for item in looped or [(literal, class_name, constant)])
    return {name for name in names if name}


def table_columns(root: Path, transition: Any) -> tuple[dict[str, list[str]], set[str]]:
    """The attribute columns of each table of a lookup transition, and the tables not found.

    As in the engine, the last columns are the target states, one per option.
    """
    columns: dict[str, list[str]] = {}
    missing: set[str] = set()
    options = [o for o in transition if isinstance(o, dict)] if isinstance(transition, list) else []
    for table in sorted({o["lookup_table_name"] for o in options if isinstance(o.get("lookup_table_name"), str)}):
        path = root / "lookup_tables" / table
        if not path.is_file():
            missing.add(table)
            continue
        with path.open(encoding="utf-8-sig") as handle:
            header = [name.strip().strip('"') for name in handle.readline().split(",")]
        attributes = header[: max(len(header) - len(options), 0)]
        columns[table] = [name for name in attributes if name and name.lower() not in COMPUTED_COLUMNS]
    return columns, missing


def scan(root: Path, java_source: Path | None = None) -> dict[str, Any]:
    modules = load_modules(root)
    writes: set[str] = set()
    reads: set[tuple[str, str, str, str]] = set()
    optional: set[tuple[str, str, str, str]] = set()
    missing_tables: set[str] = set()
    for module, states in modules.items():
        relative = f"{module}.json"
        reachable = visible_states(modules, module)
        for name, state in states.items():
            columns, missing = table_columns(root, state.get("lookup_table_transition"))
            missing_tables |= missing
            for table, names in columns.items():
                reads.update((relative, name, f"lookup table {table}", column) for column in names)
            for output in state.get("outputs", []) if state.get("type") == "Physiology" else []:
                if isinstance(output, dict) and output.get("type") == "Attribute" and isinstance(output.get("to"), str):
                    writes.add(output["to"])
            for obj in objects(state):
                target = obj.get("assign_to_attribute")
                if isinstance(target, str) and target:
                    writes.add(target)
                attr = obj.get("attribute")
                if isinstance(attr, str) and attr:
                    sets_value = any(obj.get(field) is not None for field in VALUE_FIELDS)
                    if obj.get("type") == "Counter" or (obj.get("type") == "SetAttribute" and sets_value):
                        writes.add(attr)
                    # A named distribution uses its default when the attribute is not set.
                    if "default" in obj and "type" not in obj and "condition_type" not in obj:
                        optional.add((relative, name, "distribution", attr))
                    # Conditions, observations and counters read it.
                    elif obj.get("type") != "SetAttribute":
                        reads.add((relative, name, "attribute", attr))
                for field in REFERENCE_FIELDS:
                    value = obj.get(field)
                    if isinstance(value, str) and value:
                        reads.add((relative, name, field, value))
                sampled = obj.get("sampled_data")
                series = sampled.get("attributes") if isinstance(sampled, dict) else None
                for value in series if isinstance(series, list) else []:
                    if isinstance(value, str) and value:
                        reads.add((relative, name, "sampled_data", value))
                axis = obj.get("axis_attribute_x")
                if isinstance(axis, str) and axis and axis.lower() != "time":
                    reads.add((relative, name, "axis_attribute_x", axis))
                reason = obj.get("reason")
                if isinstance(reason, str) and reason and reason not in reachable:
                    reads.add((relative, name, "reason", reason))
    from_java = java_writes(java_source) if java_source is not None else set()

    def without_writer(found: set[tuple[str, str, str, str]], known: set[str]) -> list[dict[str, str]]:
        return [
            dict(file=file, state=state, field=field, attribute=attr)
            for file, state, field, attr in sorted(found) if attr not in known
        ]

    findings = without_writer(reads, writes | from_java)
    source_note = (
        "Java assignments were recognized by pattern." if java_source is not None
        else "Java can supply these names: add --java-source to recognize them."
    )
    return {
        "notice": f"Experimental. {source_note} External sources may supply others. No execution order is checked.",
        "modules": len(modules),
        "references": len(reads),
        "assigned_by_java": (
            len(without_writer(reads, writes)) - len(findings) if java_source is not None else None
        ),
        "unresolved": len(findings),
        "distinct_names": len({item["attribute"] for item in findings}),
        "missing_tables": sorted(missing_tables),
        "findings": findings,
        "with_default": without_writer(optional, writes | from_java),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("modules", type=Path)
    parser.add_argument("--java-source", type=Path, metavar="DIR",
                        help="Synthea's src/main/java, to recognize the attributes Java assigns")
    parser.add_argument("--json", action="store_true", help="write the standalone JSON report to stdout")
    args = parser.parse_args(argv)
    try:
        report = scan(args.modules, args.java_source)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(report["notice"])
        print(f"{report['modules']} modules, {report['unresolved']} unresolved references "
              f"across {report['distinct_names']} names")
        if report["assigned_by_java"] is not None:
            print(f"{report['assigned_by_java']} other references are assigned only by Java")
        if report["with_default"]:
            print(f"{len(report['with_default'])} distributions with a default also read an "
                  "unresolved attribute (listed with --json)")
        if report["missing_tables"]:
            print("Lookup tables not found: " + ", ".join(report["missing_tables"]))
        for item in report["findings"]:
            print("{file} | {state} | {field} | {attribute}".format(**item))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
