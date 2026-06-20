import ast
from pathlib import Path
from knowledge_extractor.step_parser import parse_steps, fold_steps


def _func_src(src):
    return next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name.startswith("test"))


def test_call_result_is_pending():
    # steps_sample.py: step1 has `total = calculate_total([...])` — a call result, unresolvable
    src = Path("tests_extractor/fixtures/steps_sample.py").read_text(encoding="utf-8")
    records = parse_steps(_func_src(src), "steps_sample.py")
    fold_steps(records, [{"id": "c1", "inputs": {}, "expected": None, "_env": {}}])
    assert records[0]["step"].asserts[0].per_case == [{"id": "c1", "folded": None, "unresolved": ["total"]}]


def test_foldable_local_assign_propagates():
    # a foldable step-local assignment must propagate so the assert resolves
    src = '''
import pytest
def test_inline():
    with pytest.step("s1"):
        tax = 0.1
        assert tax > 0
'''
    records = parse_steps(_func_src(src), "inline.py")
    fold_steps(records, [{"id": "c1", "inputs": {}, "expected": None, "_env": {}}])
    assert records[0]["step"].asserts[0].per_case == [{"id": "c1", "folded": True, "unresolved": []}]
