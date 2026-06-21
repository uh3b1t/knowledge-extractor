"""IR dataclasses — the single source of truth consumed by both renderers."""
from dataclasses import dataclass, field, asdict
import json


@dataclass
class Operation:
    code: str
    line: int
    call: str | None = None
    assigns: str | None = None


@dataclass
class Assertion:
    code: str
    expr: str
    line: int
    msg: str | None = None
    per_case: list = field(default_factory=list)  # [{id, folded, unresolved}]


@dataclass
class Step:
    index: int
    text: str
    anchor: str
    operations: list[Operation] = field(default_factory=list)
    asserts: list[Assertion] = field(default_factory=list)
    samples: dict = field(default_factory=dict)
    drift: list = field(default_factory=list)  # suspect identifiers in text not in code
    nl: dict | None = None


@dataclass
class ParametrizeCase:
    id: str | None
    inputs: dict
    expected: object = None


@dataclass
class Parametrize:
    params: list = field(default_factory=list)
    cases: list[ParametrizeCase] = field(default_factory=list)


@dataclass
class TestFunction:
    __test__ = False  # tell pytest this is not a test class (name starts with "Test")
    name: str
    class_name: str | None = None
    parametrize: Parametrize | None = None
    steps: list[Step] = field(default_factory=list)


@dataclass
class TestFileIR:
    __test__ = False  # tell pytest this is not a test class (name starts with "Test")
    source: str
    module_docstring: dict = field(default_factory=dict)
    tests: list[TestFunction] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)
