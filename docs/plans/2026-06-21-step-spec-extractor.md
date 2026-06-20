# Step Spec Extractor Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Build a deterministic Python tool that parses `pytest` test files and emits a per-step spec (步骤/样本点/预期结果) enriched from the code under each `pytest.step()` block, with an optional LLM natural-language layer.

**Architecture:** Pure-AST parser (Approach A) produces an IR JSON — the single source of truth. A deterministic MD renderer and an optional LLM NL renderer (Approach B) both consume the IR. Code is never executed; safe constant-folding resolves literal/param-based expressions, everything else is marked `待推导`.

**Tech Stack:** Python ≥ 3.9 (stdlib only for Approach A: `ast`, `dataclasses`, `json`, `argparse`), `pytest`. Approach B adds an LLM client (optional, isolated).

**Reference design:** `docs/plans/2026-06-21-step-spec-extractor-design.md`

---

## Folding semantics (read before implementing)

The design doc's Section 4 IR example showed optimistic numbers like `total → 250/150/500`. **The implementation is stricter and more honest**, per the locked decision "static + AST fold, unresolved → 待推导, never execute":

- **Folding evaluates assert expressions against a per-case environment** built from the `@parametrize` values, threading foldable step-local assignments forward.
- A name resolves only if it is a parametrize param **or** a step-local assignment whose RHS is itself foldable (literal/arithmetic). A name assigned from a **function call** (e.g. `total = calculate_total(items)`) is `None` → unresolved.
- Therefore `total > 0` and `final == expected` → `待推导` (the call results `total`/`final` can't be known without executing). Only param-based / literal asserts resolve concretely (e.g. `is_member == False`).
- The `expected` parametrize value (220.0) **does** resolve as a literal, but `final` (a call result) does not.

This is intentional and matches the agreed scope; it is *not* a bug if `total`/`final` show `待推导`.

---

### Task 1: Project scaffold + git

**Files:**
- Create: `pyproject.toml`
- Create: `knowledge_extractor/__init__.py`
- Create: `tests_extractor/__init__.py`

**Step 1: Initialize git and project structure**

```bash
cd C:/Users/zheng/OneDrive/Project/knowledge-extractor
git init
mkdir -p knowledge_extractor tests_extractor
```

**Step 2: Write `pyproject.toml`**

```toml
[project]
name = "knowledge-extractor"
version = "0.1.0"
requires-python = ">=3.9"
dependencies = []

[project.scripts]
knowledge-extractor = "knowledge_extractor.cli:main"

[tool.pytest.ini_options]
testpaths = ["tests", "tests_extractor"]
```

**Step 3: Write package markers**

`knowledge_extractor/__init__.py`:
```python
"""Step Spec Extractor: turn pytest step code into structured specs."""
```

`tests_extractor/__init__.py`: (empty file)

**Step 4: Write smoke test**

`tests_extractor/test_smoke.py`:
```python
def test_package_imports():
    import knowledge_extractor
    assert knowledge_extractor.__doc__
```

**Step 5: Run smoke test**

Run: `python -m pytest tests_extractor/test_smoke.py -v`
Expected: PASS (1 test)

**Step 6: Commit**

```bash
git add pyproject.toml knowledge_extractor tests_extractor tests/test_cart_discount.py llm-wiki.md
git commit -m "chore: scaffold knowledge_extractor package"
```

---

### Task 2: `fold.py` — safe constant folder

**Files:**
- Create: `knowledge_extractor/fold.py`
- Test: `tests_extractor/test_fold.py`

**Step 1: Write the failing test**

`tests_extractor/test_fold.py`:
```python
import ast
from knowledge_extractor.fold import fold, collect_unresolved


def expr(s):
    return ast.parse(s, mode="eval").body


def test_literal_and_arith():
    assert fold(expr("50 * 5"), {}) == 250
    assert fold(expr("1 + 2 * 3"), {}) == 7


def test_dict_and_subscript():
    assert fold(expr('{"price": 50, "qty": 5}'), {}) == {"price": 50, "qty": 5}
    env = {"item": {"price": 50, "qty": 5}}
    assert fold(expr('item["price"] * item["qty"]'), env) == 250


def test_compare_and_bool():
    assert fold(expr("200 >= 200"), {}) is True
    assert fold(expr("1 == 1 and 2 > 1"), {}) is True


def test_call_and_attribute_unresolved():
    assert fold(expr("calculate_total(items)"), {}) is None
    assert fold(expr("obj.attr"), {}) is None


def test_zero_division_safe():
    assert fold(expr("1 / 0"), {}) is None


def test_unresolved_names():
    assert collect_unresolved(expr("total > 0"), {}) == ["total"]
    assert collect_unresolved(expr("final == expected"), {"expected": 220.0}) == ["final"]
    assert collect_unresolved(expr("is_member == False"), {"is_member": False}) == []
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_fold.py -v`
Expected: FAIL with `ModuleNotFoundError` / `ImportError`.

**Step 3: Write minimal implementation**

`knowledge_extractor/fold.py`:
```python
"""Safe constant folder. Never executes code. Returns None when unresolved."""
import ast
import operator

_BIN_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub,
    ast.Mult: operator.mul, ast.Div: operator.truediv,
}
_CMP_OPS = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne,
    ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge,
    ast.Is: operator.is_, ast.IsNot: operator.is_not,
}


def _slice(node: ast.Subscript):
    s = node.slice
    return s.value if isinstance(s, ast.Index) else s  # py3.8 compat


def fold(node, env):
    """Evaluate an AST expression against env (dict of name->value).
    Returns the value, or None if it cannot be safely folded."""
    if isinstance(node, ast.Expression):
        return fold(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return env.get(node.id)
    if isinstance(node, ast.List):
        vals = [fold(e, env) for e in node.elts]
        return vals if all(v is not None for v in vals) else None
    if isinstance(node, ast.Tuple):
        vals = [fold(e, env) for e in node.elts]
        return tuple(vals) if all(v is not None for v in vals) else None
    if isinstance(node, ast.Dict):
        ks = [fold(k, env) for k in node.keys]
        vs = [fold(v, env) for v in node.values]
        if any(k is None for k in ks) or any(v is None for v in vs):
            return None
        return dict(zip(ks, vs))
    if isinstance(node, ast.Subscript):
        container = fold(node.value, env)
        key = fold(_slice(node), env)
        if container is None or key is None:
            return None
        try:
            return container[key]
        except (KeyError, IndexError, TypeError):
            return None
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left, right = fold(node.left, env), fold(node.right, env)
        if left is None or right is None:
            return None
        try:
            return _BIN_OPS[type(node.op)](left, right)
        except (ZeroDivisionError, TypeError):
            return None
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        v = fold(node.operand, env)
        return (not v) if v is not None else None
    if isinstance(node, ast.Compare):
        left = fold(node.left, env)
        if left is None:
            return None
        for op, comp in zip(node.ops, node.comparators):
            right = fold(comp, env)
            if right is None or type(op) not in _CMP_OPS:
                return None
            if not _CMP_OPS[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.BoolOp):
        results = [fold(v, env) for v in node.values]
        if any(r is None for r in results):
            return None
        return all(results) if isinstance(node.op, ast.And) else any(results)
    return None  # Call, Attribute, comprehensions, etc.


def collect_unresolved(node, env):
    """Names referenced in `node` that are not (usefully) bound in env."""
    names = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and env.get(n.id) is None:
            names.add(n.id)
    return sorted(names)
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_fold.py -v`
Expected: PASS (6 tests)

**Step 5: Commit**

```bash
git add knowledge_extractor/fold.py tests_extractor/test_fold.py
git commit -m "feat: add safe constant folder (fold.py)"
```

---

### Task 3: `ir_schema.py` — IR dataclasses

**Files:**
- Create: `knowledge_extractor/ir_schema.py`
- Test: `tests_extractor/test_ir_schema.py`

**Step 1: Write the failing test**

`tests_extractor/test_ir_schema.py`:
```python
import json
from knowledge_extractor.ir_schema import (
    TestFileIR, TestFunction, Step, Operation, Assertion, Parametrize, ParametrizeCase,
)


def test_to_json_roundtrip_shape():
    ir = TestFileIR(
        source="tests/x.py",
        module_docstring={"测试步骤": ["1. do x"]},
        tests=[TestFunction(
            name="test_x",
            steps=[Step(index=1, text="步骤1: x", anchor="tests/x.py:5",
                        operations=[Operation(code="x = f()", line=5, call="f", assigns="x")],
                        asserts=[Assertion(code="assert x", expr="x", line=6,
                                           per_case=[{"id": "a", "folded": True, "unresolved": []}])])],
        )],
    )
    data = json.loads(ir.to_json())
    assert data["source"] == "tests/x.py"
    assert data["tests"][0]["steps"][0]["operations"][0]["call"] == "f"
    assert data["tests"][0]["steps"][0]["asserts"][0]["per_case"][0]["folded"] is True
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_ir_schema.py -v`
Expected: FAIL with `ImportError`.

**Step 3: Write minimal implementation**

`knowledge_extractor/ir_schema.py`:
```python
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
    name: str
    class_name: str | None = None
    parametrize: Parametrize | None = None
    steps: list[Step] = field(default_factory=list)


@dataclass
class TestFileIR:
    source: str
    module_docstring: dict = field(default_factory=dict)
    tests: list[TestFunction] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_ir_schema.py -v`
Expected: PASS (1 test)

**Step 5: Commit**

```bash
git add knowledge_extractor/ir_schema.py tests_extractor/test_ir_schema.py
git commit -m "feat: add IR schema dataclasses"
```

---

### Task 4: Parser — module docstring sections

**Files:**
- Create: `knowledge_extractor/step_parser.py`
- Test: `tests_extractor/test_parser_docstring.py`

**Step 1: Write the failing test**

`tests_extractor/test_parser_docstring.py`:
```python
import textsmith  # placeholder, do NOT add
```
— **ignore that line; actual content below.**

`tests_extractor/test_parser_docstring.py`:
```python
from knowledge_extractor.step_parser import parse_module_docstring


SAMPLE = '''"""测试用例: 购物车

测试步骤:
    1. 准备数据
    2. 调用计算

样本点:
    - 样本1: 250 元

预期结果:
    1. 总价准确
"""
'''


def test_sections_split():
    sections = parse_module_docstring(SAMPLE)
    assert sections["测试步骤"] == ["1. 准备数据", "2. 调用计算"]
    assert sections["样本点"] == ["- 样本1: 250 元"]
    assert sections["预期结果"] == ["1. 总价准确"]


def test_empty_docstring():
    assert parse_module_docstring("") == {"测试步骤": [], "样本点": [], "预期结果": []}
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_parser_docstring.py -v`
Expected: FAIL with `ImportError`.

**Step 3: Write minimal implementation**

`knowledge_extractor/step_parser.py`:
```python
"""Parse pytest test files into IR. Approach A — deterministic, pure AST."""
import ast

_SECTIONS = ("测试步骤", "样本点", "预期结果")


def parse_module_docstring(doc_or_src: str) -> dict:
    """Return {section: [lines]} for the three known sections."""
    doc = doc_or_src
    if doc.lstrip().startswith('"""') or doc.lstrip().startswith("'''"):
        try:
            doc = ast.get_docstring(ast.parse(doc_or_src))
        except Exception:
            doc = None
    sections = {s: [] for s in _SECTIONS}
    if not doc:
        return sections
    current = None
    for line in doc.splitlines():
        stripped = line.strip()
        header = _section_header(stripped)
        if header:
            current = header
            continue
        if current and stripped:
            sections[current].append(stripped)
    return sections


def _section_header(stripped):
    for s in _SECTIONS:
        if stripped.startswith(s):
            rest = stripped[len(s):].strip()
            if rest in ("", ":", "："):
                return s
    return None
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_parser_docstring.py -v`
Expected: PASS (2 tests)

**Step 5: Commit**

```bash
git add knowledge_extractor/step_parser.py tests_extractor/test_parser_docstring.py
git commit -m "feat: parse module docstring into sections"
```

---

### Task 5: Parser — `@parametrize`

**Files:**
- Modify: `knowledge_extractor/step_parser.py` (append `parse_parametrize`)
- Test: `tests_extractor/test_parser_parametrize.py`
- Test fixture: `tests_extractor/fixtures/param_sample.py`

**Step 1: Write the fixture**

`tests_extractor/fixtures/param_sample.py`:
```python
import pytest


class TestX:
    @pytest.mark.parametrize(
        ("items", "is_member", "expected"),
        [
            ([{"price": 50, "qty": 5}], False, 220.0),
            ([{"price": 50, "qty": 3}], False, 150.0),
        ],
        ids=["满减生效", "未达满减"],
    )
    def test_x(self, items, is_member, expected):
        pass
```

**Step 2: Write the failing test**

`tests_extractor/test_parser_parametrize.py`:
```python
import ast
from knowledge_extractor.step_parser import parse_parametrize


def _func(fixture):
    tree = ast.parse(open(f"tests_extractor/fixtures/{fixture}", encoding="utf-8").read())
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test"))


def test_parametrize_extraction():
    p = parse_parametrize(_func("param_sample.py"))
    assert p is not None
    assert p.params == ["items", "is_member", "expected"]
    assert len(p.cases) == 2
    assert p.cases[0].id == "满减生效"
    assert p.cases[0].inputs == {"items": [{"price": 50, "qty": 5}], "is_member": False}
    assert p.cases[0].expected == 220.0


def test_no_parametrize_returns_none():
    src = "def test_plain():\n    pass\n"
    assert parse_parametrize(next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef))) is None
```

**Step 3: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_parser_parametrize.py -v`
Expected: FAIL with `ImportError: cannot import name 'parse_parametrize'`.

**Step 4: Write minimal implementation**

Append to `knowledge_extractor/step_parser.py`:
```python
from .ir_schema import Parametrize, ParametrizeCase
from .fold import fold as _fold

_EXPECTED_NAMES = ("expected", "expect", "expected_result")


def parse_parametrize(func_node) -> Parametrize | None:
    for dec in getattr(func_node, "decorator_list", []):
        if not isinstance(dec, ast.Call):
            continue
        if not (_dotted(dec.func) or "").endswith("parametrize"):
            continue
        if len(dec.args) < 2:
            continue
        argnames = _argnames(dec.args[0])
        cases_node = dec.args[1]
        elts = cases_node.elts if isinstance(cases_node, ast.List) else []
        ids = None
        for kw in dec.keywords:
            if kw.arg == "ids" and isinstance(kw.value, ast.List):
                ids = [e.value for e in kw.value.elts if isinstance(e, ast.Constant)]
        cases = []
        for i, elt in enumerate(elts):
            case = _parse_case(elt, argnames)
            if case:
                case.id = ids[i] if ids and i < len(ids) else case.id
                cases.append(case)
        return Parametrize(params=list(argnames), cases=cases)
    return None


def _argnames(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [s.strip() for s in node.value.split(",") if s.strip()]
    if isinstance(node, ast.Tuple):
        return [e.value for e in node.elts if isinstance(e, ast.Constant)]
    return []


def _parse_case(elt, argnames):
    values = list(elt.args) if isinstance(elt, ast.Call) else (
        list(elt.elts) if isinstance(elt, ast.Tuple) else [elt])
    if len(values) != len(argnames):
        return None
    bindings = {name: _fold(v, {}) for name, v in zip(argnames, values)}
    exp_key = next((k for k in _EXPECTED_NAMES if k in bindings), None)
    inputs = {k: v for k, v in bindings.items() if k != exp_key}
    expected = bindings.get(exp_key)
    return ParametrizeCase(id=None, inputs=inputs, expected=expected)


def _dotted(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        base = _dotted(node.value)
        return f"{base}.{node.attr}" if base else node.attr
    return ""
```

**Step 5: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_parser_parametrize.py -v`
Expected: PASS (2 tests)

**Step 6: Commit**

```bash
git add knowledge_extractor/step_parser.py tests_extractor/test_parser_parametrize.py tests_extractor/fixtures/param_sample.py
git commit -m "feat: parse @parametrize into IR cases"
```

---

### Task 6: Parser — `pytest.step()` blocks (operations/asserts/anchors)

**Files:**
- Modify: `knowledge_extractor/step_parser.py` (append `parse_steps`)
- Test: `tests_extractor/fixtures/steps_sample.py`
- Test: `tests_extractor/test_parser_steps.py`

**Step 1: Write the fixture**

`tests_extractor/fixtures/steps_sample.py`:
```python
import pytest


def calculate_total(items):
    return sum(i["price"] * i["qty"] for i in items)


def test_steps():
    with pytest.step("步骤1: 算总价"):
        total = calculate_total([{"price": 50, "qty": 5}])
        assert total > 0, "总价应大于 0"

    with pytest.step("步骤2: 校验"):
        assert total == 250
```

**Step 2: Write the failing test**

`tests_extractor/test_parser_steps.py`:
```python
import ast
from knowledge_extractor.step_parser import parse_steps


def _func(name):
    tree = ast.parse(open(f"tests_extractor/fixtures/{name}", encoding="utf-8").read())
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test"))


def test_step_blocks_extracted():
    steps = parse_steps(_func("steps_sample.py"), "steps_sample.py")
    assert len(steps) == 2
    s1 = steps[0]
    assert s1.index == 1
    assert "算总价" in s1.text
    assert s1.anchor == "steps_sample.py:8"
    assert len(s1.operations) == 1
    assert s1.operations[0].call == "calculate_total"
    assert s1.operations[0].assigns == "total"
    assert len(s1.asserts) == 1
    assert s1.asserts[0].expr == "total > 0"
    assert s1.asserts[0].msg == "总价应大于 0"


def test_step_without_operation():
    s2 = parse_steps(_func("steps_sample.py"), "steps_sample.py")[1]
    assert s2.operations == []
    assert s2.asserts[0].expr == "total == 250"
```

**Step 3: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_parser_steps.py -v`
Expected: FAIL with `ImportError: cannot import name 'parse_steps'`.

**Step 4: Write minimal implementation**

Append to `knowledge_extractor/step_parser.py`:
```python
from .ir_schema import Step, Operation, Assertion


def parse_steps(func_node, source) -> list:
    """Return [Step] with operations/asserts/anchors. Per-case folding filled later."""
    steps = []
    idx = 0
    for stmt in func_node.body:
        if not _is_step_with(stmt):
            continue
        idx += 1
        call = stmt.items[0].context_expr
        text = call.args[0].value if call.args and isinstance(call.args[0], ast.Constant) else ""
        ops, asserts = [], []
        assigns_ast, asserts_ast = [], []
        for inner in stmt.body:
            if isinstance(inner, ast.Assign) and isinstance(inner.targets[0], ast.Name):
                ops.append(Operation(
                    code=ast.unparse(inner), line=inner.lineno,
                    call=_dotted(inner.value.func) if isinstance(inner.value, ast.Call) else None,
                    assigns=inner.targets[0].id,
                ))
                assigns_ast.append(inner)
            elif isinstance(inner, ast.Expr) and isinstance(inner.value, ast.Call):
                ops.append(Operation(code=ast.unparse(inner), line=inner.lineno,
                                     call=_dotted(inner.value.func)))
            elif isinstance(inner, ast.Assert):
                msg = None
                if inner.msg is not None:
                    msg = inner.msg.value if isinstance(inner.msg, ast.Constant) else ast.unparse(inner.msg)
                asserts.append(Assertion(code=ast.unparse(inner), expr=ast.unparse(inner.test),
                                         line=inner.lineno, msg=msg))
                asserts_ast.append(inner)
        steps.append({
            "step": Step(index=idx, text=text, anchor=f"{source}:{stmt.lineno}",
                         operations=ops, asserts=asserts),
            "assigns_ast": assigns_ast, "asserts_ast": asserts_ast,
        })
    return steps
```

Note: `parse_steps` returns the raw step records (with AST) so the folding pass can use them; `parse_file` will unwrap to plain `Step` objects.

**Step 5: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_parser_steps.py -v`
Expected: PASS (2 tests). *(Test accesses `steps[0]` expecting a `Step` — update the test to index `["step"]` if you kept the dict shape; simplest is to have the test read `steps[0]["step"]`. Adjust the test accordingly before running.)*

**Step 6: Commit**

```bash
git add knowledge_extractor/step_parser.py tests_extractor/fixtures/steps_sample.py tests_extractor/test_parser_steps.py
git commit -m "feat: parse pytest.step() blocks with operations/asserts"
```

---

### Task 7: Parser — per-case expected folding

**Files:**
- Modify: `knowledge_extractor/step_parser.py` (append `fold_steps`)
- Test: `tests_extractor/test_parser_folding.py`

**Step 1: Write the failing test**

`tests_extractor/test_parser_folding.py`:
```python
import ast
from knowledge_extractor.step_parser import parse_parametrize, parse_steps, fold_steps
from tests_extractor.fixtures import steps_sample  # noqa  (ensures import path)
import pathlib


SRC = pathlib.Path("tests_extractor/fixtures/steps_sample.py").read_text(encoding="utf-8")


def _func(src):
    return next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name.startswith("test"))


def test_call_result_is_pending():
    # steps_sample has no parametrize; emulate one case via fold_steps directly
    records = parse_steps(_func(SRC), "steps_sample.py")
    fold_steps(records, [{"id": "c1", "inputs": {}, "expected": None, "_env": {}}])
    s1 = records[0]["step"]
    # total comes from calculate_total(...) -> unresolved
    assert s1.asserts[0].per_case == [{"id": "c1", "folded": None, "unresolved": ["total"]}]


def test_literal_assert_resolves():
    records = parse_steps(_func(SRC), "steps_sample.py")
    fold_steps(records, [{"id": "c1", "inputs": {"total": 250}, "expected": None, "_env": {"total": 250}}])
    s2 = records[1]["step"]
    assert s2.asserts[0].per_case == [{"id": "c1", "folded": True, "unresolved": []}]
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_parser_folding.py -v`
Expected: FAIL with `ImportError: cannot import name 'fold_steps'`.

**Step 3: Write minimal implementation**

Append to `knowledge_extractor/step_parser.py`:
```python
from .fold import fold as _fold, collect_unresolved as _unresolved


def fold_steps(step_records, cases):
    """For each case, thread env through steps and fold each assert's test expr.
    `cases`: list of dicts with keys id, inputs, expected, (optional) _env."""
    for case in cases:
        env = dict(case.get("_env") or case["inputs"])
        if case.get("expected") is not None and not case["inputs"]:
            pass
        for rec in step_records:
            for assign in rec["assigns_ast"]:
                name = assign.targets[0].id
                env[name] = _fold(assign.value, env)  # None => unresolved
            for i, asrt in enumerate(rec["asserts_ast"]):
                folded = _fold(asrt.test, env)
                unresolved = _unresolved(asrt.test, env) if folded is None else []
                rec["step"].asserts[i].per_case.append(
                    {"id": case["id"], "folded": folded, "unresolved": unresolved})
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_parser_folding.py -v`
Expected: PASS (2 tests)

**Step 5: Commit**

```bash
git add knowledge_extractor/step_parser.py tests_extractor/test_parser_folding.py
git commit -m "feat: fold asserts per parametrize case"
```

---

### Task 8: Parser — `parse_file` end-to-end on the real sample

**Files:**
- Modify: `knowledge_extractor/step_parser.py` (append `parse_file`)
- Test: `tests_extractor/test_parse_file.py`

**Step 1: Write the failing test**

`tests_extractor/test_parse_file.py`:
```python
from knowledge_extractor.step_parser import parse_file


def test_real_sample():
    ir = parse_file("tests/test_cart_discount.py")
    assert ir.source.endswith("test_cart_discount.py")
    # module docstring sections
    assert any("准备购物车数据" in x for x in ir.module_docstring["测试步骤"])
    assert any("样本1" in x for x in ir.module_docstring["样本点"])
    assert any("满减规则" in x for x in ir.module_docstring["预期结果"])
    # one test function
    assert len(ir.tests) == 1
    t = ir.tests[0]
    assert t.name == "test_discount"
    assert t.class_name == "TestCartDiscount"
    # parametrize
    assert t.parametrize.params == ["items", "is_member", "expected"]
    assert len(t.parametrize.cases) == 3
    assert [c.expected for c in t.parametrize.cases] == [220.0, 150.0, 423.0]
    assert t.parametrize.cases[0].id == "满减生效"
    # 3 steps
    assert len(t.steps) == 3
    s1 = t.steps[0]
    assert s1.operations[0].call == "calculate_total"
    assert s1.operations[0].assigns == "total"
    assert s1.asserts[0].expr == "total > 0"
    # total is a call result -> 待推导 across all 3 cases
    assert all(pc["folded"] is None and pc["unresolved"] == ["total"]
               for pc in s1.asserts[0].per_case)
    # step3: final == expected -> final unresolved, expected literal known
    s3 = t.steps[2]
    assert s3.asserts[0].expr == "final == expected"
    assert all(pc["unresolved"] == ["final"] for pc in s3.asserts[0].per_case)
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_parse_file.py -v`
Expected: FAIL with `ImportError: cannot import name 'parse_file'`.

**Step 3: Write minimal implementation**

Append to `knowledge_extractor/step_parser.py`:
```python
from pathlib import Path
from .ir_schema import TestFileIR, TestFunction


def parse_file(path: str) -> TestFileIR:
    p = Path(path)
    src = p.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(p))
    source = str(p)

    # module docstring
    doc = ast.get_docstring(tree)
    sections = {s: [] for s in _SECTIONS}
    if doc:
        current = None
        for line in doc.splitlines():
            stripped = line.strip()
            header = _section_header(stripped)
            if header:
                current = header
                continue
            if current and stripped:
                sections[current].append(stripped)

    tests = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
            tests.append(_parse_test_function(node, source))
    return TestFileIR(source=source, module_docstring=sections, tests=tests)


def _parse_test_function(func_node, source) -> TestFunction:
    param = parse_parametrize(func_node)
    records = parse_steps(func_node, source)
    if param and param.cases:
        cases = [{"id": c.id, "inputs": c.inputs, "expected": c.expected,
                  "_env": {**c.inputs, **({"expected": c.expected} if c.expected is not None else {})}}
                 for c in param.cases]
        fold_steps(records, cases)
    for rec in records:
        rec["step"].samples = {"source": "parametrize", "count": len(param.cases) if param else 0}
    return TestFunction(
        name=func_node.name,
        class_name=_enclosing_class(func_node),
        parametrize=param,
        steps=[rec["step"] for rec in records],
    )


def _enclosing_class(func_node):
    # FunctionDef doesn't carry parent; re-derive from name presence is unreliable.
    # For simplicity, return None unless set by caller. (Class detection handled in parse_file if needed.)
    return None
```

> **Note:** `_enclosing_class` returns `None` by default. To populate `class_name` correctly, walk the tree for `ast.ClassDef` in `parse_file` and map methods → class. Add this refinement: in `parse_file`, iterate `tree.body` for top-level `ClassDef`/`FunctionDef`, recursing one level, and pass the class name into `_parse_test_function`. Update the test's `class_name` expectation only if you skip this; otherwise implement the walk. Recommended: implement it so `class_name == "TestCartDiscount"` passes.

Refined `parse_file` test-function discovery (replace the `ast.walk` loop):
```python
    tests = []
    for top in tree.body:
        if isinstance(top, ast.ClassDef):
            for m in top.body:
                if isinstance(m, ast.FunctionDef) and m.name.startswith("test"):
                    tests.append(_parse_test_function(m, source, top.name))
        elif isinstance(top, ast.FunctionDef) and top.name.startswith("test"):
            tests.append(_parse_test_function(top, source, None))
```
And update `_parse_test_function(func_node, source, class_name)` + `Step.samples` accordingly.

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_parse_file.py -v`
Expected: PASS (1 test)

**Step 5: Commit**

```bash
git add knowledge_extractor/step_parser.py tests_extractor/test_parse_file.py
git commit -m "feat: parse_file end-to-end on real sample"
```

---

### Task 9: `render_md.py` — deterministic MD renderer

**Files:**
- Create: `knowledge_extractor/render_md.py`
- Test: `tests_extractor/test_render_md.py`

**Step 1: Write the failing test**

`tests_extractor/test_render_md.py`:
```python
from knowledge_extractor.step_parser import parse_file
from knowledge_extractor.render_md import render


def test_render_contains_key_sections():
    ir = parse_file("tests/test_cart_discount.py")
    md = render(ir)
    assert "test_cart_discount.py" in md
    assert "测试步骤" in md and "样本点" in md and "预期结果" in md
    assert "[步骤1]" in md
    assert "calculate_total" in md
    assert "待推导" in md  # total is unresolved
    assert "220.0" in md or "220" in md  # expected literal surfaces somewhere
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_render_md.py -v`
Expected: FAIL with `ImportError`.

**Step 3: Write minimal implementation**

`knowledge_extractor/render_md.py`:
```python
from pathlib import Path


def render(ir) -> str:
    out = [f"# {Path(ir.source).name} — 测试规格", ""]
    for sec in ("测试步骤", "样本点", "预期结果"):
        items = ir.module_docstring.get(sec, [])
        if items:
            out.append(f"## {sec}")
            out += [f"- {x}" for x in items]
            out.append("")
    for t in ir.tests:
        out.append(f"## 测试: {t.name}" + (f" （{t.class_name}）" if t.class_name else ""))
        if t.parametrize:
            out.append(f"- 参数: {', '.join(t.parametrize.params)}")
            out.append(f"- 样本: {len(t.parametrize.cases)} 组 — "
                       f"期望值 {[c.expected for c in t.parametrize.cases]}")
        out.append("")
        for s in t.steps:
            out.append(f"### [步骤{s.index}] {s.text}")
            out.append(f"`{s.anchor}`")
            for op in s.operations:
                tag = f"（调用 `{op.call}`，赋值给 `{op.assigns}`）" if op.call else ""
                out.append(f"- 操作: `{op.code}` {tag}".rstrip())
            for a in s.asserts:
                out.append(f"- 断言: `{a.expr}`"
                           + (f" — {a.msg}" if a.msg else ""))
                for pc in a.per_case:
                    if pc["folded"] is None:
                        names = ", ".join(pc["unresolved"]) or "未知"
                        out.append(f"  - {pc['id'] or '?'}: 待推导（依赖 {names}）")
                    else:
                        out.append(f"  - {pc['id'] or '?'}: {pc['folded']}")
            out.append("")
    return "\n".join(out)
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_render_md.py -v`
Expected: PASS (1 test)

**Step 5: Run the tool on the real sample and eyeball the output**

Run: `python -m knowledge_extractor.cli tests/test_cart_discount.py --out specs/`
Then open `specs/test_cart_discount.spec.md` and confirm the per-step spec looks like the agreed shape.

**Step 6: Commit**

```bash
git add knowledge_extractor/render_md.py tests_extractor/test_render_md.py
git commit -m "feat: deterministic MD renderer"
```

---

### Task 10: `cli.py` — orchestration

**Files:**
- Create: `knowledge_extractor/cli.py`
- Test: `tests_extractor/test_cli.py`

**Step 1: Write the failing test**

`tests_extractor/test_cli.py`:
```python
import json
from pathlib import Path
from knowledge_extractor.cli import main


def test_cli_writes_specs(tmp_path):
    out = tmp_path / "specs"
    rc = main(["tests/test_cart_discount.py", "--out", str(out)])
    assert rc == 0
    assert (out / "test_cart_discount.spec.json").exists()
    assert (out / "test_cart_discount.spec.md").exists()
    data = json.loads((out / "test_cart_discount.spec.json").read_text(encoding="utf-8"))
    assert data["tests"][0]["name"] == "test_discount"
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_cli.py -v`
Expected: FAIL with `ImportError`.

**Step 3: Write minimal implementation**

`knowledge_extractor/cli.py`:
```python
import argparse
from pathlib import Path
from .step_parser import parse_file
from .render_md import render


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="knowledge-extractor")
    ap.add_argument("path", help="test file or directory")
    ap.add_argument("--out", default="specs")
    ap.add_argument("--nl", action="store_true", help="enrich with LLM natural language (Approach B)")
    args = ap.parse_args(argv)

    target = Path(args.path)
    files = sorted(target.rglob("test_*.py")) if target.is_dir() else [target]
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    for f in files:
        ir = parse_file(str(f))
        (out_dir / f"{f.stem}.spec.json").write_text(ir.to_json(), encoding="utf-8")
        (out_dir / f"{f.stem}.spec.md").write_text(render(ir), encoding="utf-8")
        if args.nl:
            try:
                from .render_nl import enrich
                enrich(ir, out=out_dir, stem=f.stem)
            except ImportError:
                pass  # Approach B not installed; skip silently
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_cli.py -v`
Expected: PASS (1 test)

**Step 5: Full suite green check**

Run: `python -m pytest -v`
Expected: all tests PASS.

**Step 6: Commit**

```bash
git add knowledge_extractor/cli.py tests_extractor/test_cli.py
git commit -m "feat: CLI orchestration writes spec.json + spec.md"
```

---

### Task 11 (OPTIONAL — Approach B): `render_nl.py` with grounding validator + cache

Only do this if you want the LLM natural-language layer. It is **fully optional** — Tasks 1–10 deliver a complete, useful deterministic tool.

**Files:**
- Create: `knowledge_extractor/render_nl.py`
- Test: `tests_extractor/test_render_nl.py`

**Step 1: Write the failing test**

`tests_extractor/test_render_nl.py`:
```python
from knowledge_extractor.render_nl import is_grounded, identifier_set, step_hash


def test_identifier_set_from_ir_step():
    from knowledge_extractor.ir_schema import Step, Operation, Assertion
    s = Step(index=1, text="x", anchor="f.py:1",
             operations=[Operation(code="total = calculate_total(items)", line=1, call="calculate_total", assigns="total")],
             asserts=[Assertion(code="assert total > 0", expr="total > 0", line=2)])
    ids = identifier_set(s)
    assert {"total", "calculate_total", "items"} <= ids


def test_grounded_accepts_known_ids():
    assert is_grounded("调用 calculate_total 把 items 算成 total", {"calculate_total", "items", "total"}) is True


def test_grounded_rejects_hallucinated_fn():
    assert is_grounded("调用 compute_revenue 计算", {"calculate_total", "items"}) is False


def test_step_hash_stable():
    from knowledge_extractor.ir_schema import Step
    s = Step(index=1, text="x", anchor="f.py:1")
    assert step_hash(s) == step_hash(s)
```

**Step 2: Run test to verify it fails**

Run: `python -m pytest tests_extractor/test_render_nl.py -v`
Expected: FAIL with `ImportError`.

**Step 3: Write minimal implementation**

`knowledge_extractor/render_nl.py`:
```python
"""Approach B (optional): LLM natural-language phrasing, grounded in IR facts + hash-cached."""
import hashlib
import re
from dataclasses import asdict
from pathlib import Path

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def identifier_set(step) -> set:
    """All identifiers (call/assigns/expr vars) the LLM is allowed to reference."""
    ids = set()
    for op in step.operations:
        if op.call:
            ids.add(op.call)
        if op.assigns:
            ids.add(op.assigns)
        ids.update(_TOKEN.findall(op.code))
    for a in step.asserts:
        ids.update(_TOKEN.findall(a.expr))
        if a.msg:
            ids.update(_TOKEN.findall(a.msg))
    ids.discard("assert")
    return ids


def is_grounded(text: str, allowed: set) -> bool:
    """True iff every latin identifier token in `text` exists in `allowed`.
    Chinese text is not token-checked (business prose)."""
    for tok in _TOKEN.findall(text):
        if tok not in allowed:
            return False
    return True


def step_hash(step) -> str:
    return hashlib.sha256(repr(asdict(step)).encode("utf-8")).hexdigest()


def enrich(ir, out: Path, stem: str, llm=lambda prompt: ""):
    """Fill step.nl with grounded business prose. `llm` is a callable(prompt)->str.
    Cached per step by content hash in out/<stem>.nl.cache.json."""
    cache_path = out / f"{stem}.nl.cache.json"
    cache = {}
    if cache_path.exists():
        import json
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    allowed_global = set()
    for t in ir.tests:
        for s in t.steps:
            allowed = identifier_set(s)
            h = step_hash(s)
            if h in cache and is_grounded(cache[h], allowed):
                s.nl = {"text": cache[h]}
                continue
            prompt = _prompt(s)
            text = (llm(prompt) or "").strip()
            if text and is_grounded(text, allowed):
                s.nl = {"text": text}
                cache[h] = text
            # else: leave nl=None, fall back to code-level (never corrupt facts)
    import json
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def _prompt(step) -> str:
    ops = "; ".join(o.code for o in step.operations) or "(无操作)"
    asserts = "; ".join(a.expr for a in step.asserts) or "(无断言)"
    return (f"用一句中文概括这个测试步骤的业务含义，只能使用下列标识符："
            f"{sorted(identifier_set(step))}。步骤名：{step.text}。"
            f"操作：{ops}。断言：{asserts}。")
```

**Step 4: Run test to verify it passes**

Run: `python -m pytest tests_extractor/test_render_nl.py -v`
Expected: PASS (4 tests)

**Step 5: Wire the real LLM (separate from tests)**

In `cli.py`, the `--nl` path calls `enrich(ir, out, stem)`. To use a real model, inject an `llm` callable (e.g. an OpenAI/Anthropic client wrapper) by editing `enrich`'s default or passing it through. Keep the grounding validator as the hard gate — it rejects any output referencing an identifier not in `identifier_set(step)`.

**Step 6: Commit**

```bash
git add knowledge_extractor/render_nl.py tests_extractor/test_render_nl.py
git commit -m "feat: optional LLM NL renderer with grounding validator + cache"
```

---

## Definition of Done

- `python -m pytest -v` is fully green (Tasks 1–10; Task 11 if included).
- `python -m knowledge_extractor.cli tests/test_cart_discount.py --out specs/` produces `specs/test_cart_discount.spec.json` and `specs/test_cart_discount.spec.md` whose per-step content matches the agreed shape.
- Call results (`total`, `final`) correctly show `待推导`; parametrize `expected` literals (220.0/150.0/423.0) and param-based asserts resolve concretely.
- Each task committed separately with a conventional-commit message.

## Phase 2 (out of scope, documented)

Given an *incomplete* step IR (text only, missing operations/asserts), infer business content and generate code. Reuses `ir_schema` + `fold` + a future `generate.py`. The IR schema is already shaped to accept this — no rework needed.
