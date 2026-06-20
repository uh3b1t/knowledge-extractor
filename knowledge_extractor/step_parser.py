"""Parse pytest test files into IR. Approach A — deterministic, pure AST."""
import ast

from .ir_schema import Parametrize, ParametrizeCase
from .fold import fold as _fold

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
