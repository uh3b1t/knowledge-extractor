"""Parse pytest test files into IR. Approach A — deterministic, pure AST."""
import ast
from pathlib import Path

from .ir_schema import Parametrize, ParametrizeCase, Operation, Assertion, Step, TestFileIR, TestFunction
from .fold import fold as _fold, collect_unresolved as _unresolved
from .grounding import text_drift

_SECTIONS = ("测试步骤", "样本点", "预期结果")


def parse_module_docstring(doc_or_src: str) -> dict:
    """Return {section: [lines]} for the three known sections.

    Accepts either a raw docstring text, or source that starts with a triple-quoted
    string (in which case the docstring is extracted via ast)."""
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


def _is_step_with(stmt):
    """True if stmt is `with <something>.step(...)` (matches pytest.step, allure.step, etc.)."""
    if not (isinstance(stmt, ast.With) and len(stmt.items) == 1):
        return False
    ctx = stmt.items[0].context_expr
    if not isinstance(ctx, ast.Call):
        return False
    name = _dotted(ctx.func)
    return name.endswith(".step") or name == "step"


def parse_steps(func_node, source):
    """Return step records [{step: Step, assigns_ast: [...], asserts_ast: [...]}].
    Per-case folding is filled later by fold_steps."""
    records = []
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
        step = Step(index=idx, text=text, anchor=f"{source}:{stmt.lineno}",
                    operations=ops, asserts=asserts)
        step.drift = text_drift(step)
        records.append({
            "step": step,
            "assigns_ast": assigns_ast, "asserts_ast": asserts_ast,
        })
    return records


def fold_steps(step_records, cases):
    """For each case, thread env through steps and fold each assert's test expr.
    `cases`: list of dicts with keys id, inputs, expected, (optional) _env.
    Mutates each step's asserts[i].per_case, appending one entry per case in case order."""
    for case in cases:
        env = dict(case.get("_env") or case["inputs"])
        for rec in step_records:
            for assign in rec["assigns_ast"]:
                name = assign.targets[0].id
                env[name] = _fold(assign.value, env)  # None => unresolved
            for i, asrt in enumerate(rec["asserts_ast"]):
                folded = _fold(asrt.test, env)
                unresolved = _unresolved(asrt.test, env) if folded is None else []
                rec["step"].asserts[i].per_case.append(
                    {"id": case["id"], "folded": folded, "unresolved": unresolved})


def parse_file(path):
    """Parse a pytest test file into a TestFileIR (single source of truth)."""
    p = Path(path)
    src = p.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(p))
    source = str(p).replace("\\", "/")
    sections = parse_module_docstring(ast.get_docstring(tree) or "")
    tests = []
    for top in tree.body:
        if isinstance(top, ast.ClassDef):
            for m in top.body:
                if isinstance(m, ast.FunctionDef) and m.name.startswith("test"):
                    tests.append(_parse_test_function(m, source, top.name))
        elif isinstance(top, ast.FunctionDef) and top.name.startswith("test"):
            tests.append(_parse_test_function(top, source, None))
    return TestFileIR(source=source, module_docstring=sections, tests=tests)


def _parse_test_function(func_node, source, class_name):
    param = parse_parametrize(func_node)
    records = parse_steps(func_node, source)
    if param and param.cases:
        exp_name = next((n for n in _EXPECTED_NAMES if n in (param.params or [])), None)
        cases = []
        for c in param.cases:
            env = dict(c.inputs)
            if exp_name is not None:
                env[exp_name] = c.expected
            cases.append({"id": c.id, "inputs": c.inputs, "expected": c.expected, "_env": env})
        fold_steps(records, cases)
    for rec in records:
        rec["step"].samples = {"source": "parametrize", "count": len(param.cases) if param else 0}
    return TestFunction(
        name=func_node.name,
        class_name=class_name,
        parametrize=param,
        steps=[rec["step"] for rec in records],
    )
