"""[VALIDATE] The module file and the structured result of a module validation.

The module file is the conditions JSON of ``synthea-prevalence`` with an optional
``module`` block describing the module::

    {"module": {"name": "Myocardial infarction",
                "synthea_modules": ["myocardial_infarction.json"]},
     "conditions": [{"name": "Myocardial infarction",
                     "codes": ["22298006", "401303003", "401314000"],
                     "acute": true,
                     "expected": {"lifetime": 0.03, "incidence": 2.5,
                                  "source": "..."}}]}

Expected values may use the three measures (``point`` and ``lifetime`` as proportions,
``incidence`` per 1,000 person-years). An optional ``observations`` list describes
observation values (see :mod:`synthea_quality.observations.definitions`); a file with
observations may leave ``conditions`` out, unless a cohort names one. An optional
``medications`` list measures the share of a cohort with each medication (see
:mod:`synthea_quality.medications.definitions`). The report embeds
the prevalence, incidence and observation results as their own commands produce them
(``to_dict``), so there is one JSON layout per result, versioned here as a whole by
``MODULE_VALIDATION_SCHEMA_VERSION``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from synthea_quality import __version__
from synthea_quality.checks import relationships
from synthea_quality.export_history import ExportHistory
from synthea_quality.incidence.models import ConditionIncidence, Window
from synthea_quality.indexed.definitions import (
    CrossSpec,
    IndexSpec,
    Outcome,
    load_crosses,
    load_indexed,
)
from synthea_quality.indexed.models import IndexedCohortResult
from synthea_quality.medications.costs import Costs
from synthea_quality.medications.definitions import MedicationDefinition, load_medications
from synthea_quality.medications.models import DEFINITIONS as MEDICATION_DEFINITIONS
from synthea_quality.medications.models import MedicationResult
from synthea_quality.models import utc_now_iso
from synthea_quality.observations.definitions import (
    ObservationDefinition,
    load_module_observations,
    read_module_json,
)
from synthea_quality.observations.models import ObservationResult
from synthea_quality.observations.models import definitions as observation_definitions
from synthea_quality.prevalence.definitions import ConditionDefinition, DefinitionError
from synthea_quality.prevalence.models import (
    CodeRef,
    ConditionResult,
    ExpectedComparison,
)
from synthea_quality.profile.models import ProfileSection, ReferenceDate, TableInput

MODULE_VALIDATION_SCHEMA_VERSION = 1


@dataclass(frozen=True, slots=True)
class ModuleInfo:
    """What the module file says about the module (all optional)."""

    name: str | None = None
    synthea_modules: tuple[str, ...] = ()
    description: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "synthea_modules": list(self.synthea_modules),
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class ModuleFile:
    """Everything a module file asks for."""

    module: ModuleInfo
    conditions: tuple[ConditionDefinition, ...]
    observations: tuple[ObservationDefinition, ...] = ()
    medications: tuple[MedicationDefinition, ...] = ()
    index: IndexSpec | None = None
    outcomes: tuple[Outcome, ...] = ()
    crosses: tuple[CrossSpec, ...] = ()
    required_diagnoses: tuple[relationships.Rule, ...] = ()


def load_module(path: str | Path) -> ModuleFile:
    """The module block, the conditions, the observations and the medications of a file.

    ``conditions`` may be left out when the file has ``observations`` or ``medications``,
    unless one of their cohorts names a condition.

    :raises DefinitionError: the file, its ``module`` block, its conditions, observations
        or medications cannot be used as given.
    """
    file_path = Path(path)
    data = read_module_json(file_path)
    rules = relationships.load_rules(data)
    if not rules and not {"conditions", "observations", "medications"} & set(data):
        if isinstance(data.get("states"), dict):
            raise DefinitionError(
                f"{file_path} looks like a Synthea simulation module. Expected an analysis profile "
                "with a non-empty 'conditions', 'observations' or 'medications' list. "
                "See examples/covid19.json."
            )
        raise DefinitionError(
            f"module file {file_path} needs a non-empty 'conditions', 'observations' or "
            f"'medications' list"
        )
    definitions, observations = load_module_observations(file_path)
    medications = load_medications(
        data, origin=str(file_path), condition_names={c.name for c in definitions}
    )
    index, outcomes = load_indexed(
        data, origin=str(file_path), condition_names={c.name for c in definitions}
    )
    crosses = load_crosses(data, origin=str(file_path), outcomes=outcomes)
    block = data.get("module", {})
    if not isinstance(block, dict):
        raise DefinitionError(f"{file_path}: 'module' must be an object")
    unknown = sorted(set(block) - {"name", "synthea_modules", "description"})
    if unknown:
        raise DefinitionError(f"{file_path}: unknown key(s) in 'module': {unknown}")
    name, modules, description = (
        block.get("name"),
        block.get("synthea_modules", []),
        block.get("description"),
    )
    if name is not None and not isinstance(name, str):
        raise DefinitionError(f"{file_path}: module 'name' must be a string")
    if description is not None and not isinstance(description, str):
        raise DefinitionError(f"{file_path}: module 'description' must be a string")
    if not isinstance(modules, list) or not all(isinstance(m, str) for m in modules):
        raise DefinitionError(f"{file_path}: 'synthea_modules' must be a list of strings")
    return ModuleFile(
        ModuleInfo(name, tuple(modules), description),
        definitions,
        observations,
        medications,
        index=index,
        outcomes=outcomes,
        crosses=crosses,
        required_diagnoses=rules,
    )


@dataclass(frozen=True, slots=True)
class ConditionValidation:
    """One condition of the module: its prevalence and its incidence."""

    name: str
    codes: tuple[CodeRef, ...]
    acute: bool
    prevalence: ConditionResult
    incidence: ConditionIncidence

    @property
    def references(self) -> tuple[ExpectedComparison, ...]:
        """Every expected value with its observed counterpart, point, lifetime, incidence."""
        return (*self.prevalence.expected, *self.incidence.expected)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "codes": [code.to_dict() for code in self.codes],
            "acute": self.acute,
            "prevalence": self.prevalence.to_dict(),
            "incidence": self.incidence.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class ModuleValidationReport:
    """The complete result of one module validation."""

    data_dir: str
    module_file: str
    module: ModuleInfo
    reference_date: ReferenceDate | None
    reference_reason: str | None
    age_bands: tuple[int, ...]
    alive: int | None
    population: tuple[ProfileSection, ...]
    conditions: tuple[ConditionValidation, ...]
    incidence_window: Window | None = None
    incidence_population: str = "all"
    observations: tuple[ObservationResult, ...] = ()
    medications: tuple[MedicationResult, ...] = ()
    indexed: IndexedCohortResult | None = None
    history: dict[str, Any] = field(default_factory=dict)
    cohort: dict[str, Any] = field(default_factory=dict)
    inputs: tuple[TableInput, ...] = ()
    notes: tuple[str, ...] = ()
    #: The metadata file's exported history as read in one place (drives the top notice).
    export_history: ExportHistory = field(default_factory=ExportHistory.no_metadata)
    generated_at: str = field(default_factory=utc_now_iso)
    tool_version: str = __version__
    medication_costs: Costs | None = None
    required_diagnoses: tuple[relationships.Result, ...] = ()

    @property
    def incomplete(self) -> bool:
        return any(item.state.value == "unreadable" for item in self.inputs)

    def to_dict(self) -> dict[str, Any]:
        data = {
            "schema_version": MODULE_VALIDATION_SCHEMA_VERSION,
            "tool_version": self.tool_version,
            "generated_at": self.generated_at,
            "data_dir": self.data_dir,
            "module_file": self.module_file,
            "module": self.module.to_dict(),
            "reference_date": self.reference_date.to_dict() if self.reference_date else None,
            "reference_reason": self.reference_reason,
            "age_bands": list(self.age_bands),
            "alive": self.alive,
            "incidence_window": self.incidence_window.to_dict() if self.incidence_window else None,
            "incidence_population": self.incidence_population,
            "history": _sorted(self.history),
            "cohort": _sorted(self.cohort),
            "inputs": [item.to_dict() for item in self.inputs],
            "notes": list(self.notes),
            "export_history": self.export_history.to_dict(),
            "population": [section.to_dict() for section in self.population],
            "conditions": [condition.to_dict() for condition in self.conditions],
            "observations": [item.to_dict() for item in self.observations],
            "observation_definitions": observation_definitions() if self.observations else None,
            "medications": [item.to_dict() for item in self.medications],
            "medication_definitions": dict(MEDICATION_DEFINITIONS) if self.medications else None,
        }
        if self.required_diagnoses:
            data["required_diagnoses"] = {
                "notice": relationships.NOTICE,
                "rules": [result.to_dict() for result in self.required_diagnoses],
            }
        if self.indexed is not None:
            data["indexed_cohort"] = self.indexed.to_dict()
        return data

    def to_json(self, *, indent: int | None = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)


def _sorted(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _sorted(value[key]) for key in sorted(value)}
    if isinstance(value, (list, tuple)):
        return [_sorted(item) for item in value]
    return value
