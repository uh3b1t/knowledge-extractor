import ast
from knowledge_extractor.grounding import text_drift, identifier_set, tokens
from knowledge_extractor.ir_schema import Step, Operation, Assertion


def _step(text, ops=None, asserts=None):
    return Step(index=1, text=text, anchor="f.py:1",
                operations=ops or [], asserts=asserts or [])


def test_drift_flags_identifier_not_in_code():
    s = _step("调用 compute_revenue 计算收入",
              ops=[Operation(code="total = calculate_total(items)", line=1, call="calculate_total", assigns="total")])
    assert text_drift(s) == ["compute_revenue"]


def test_no_drift_when_text_identifiers_in_code():
    s = _step("调用 calculate_total 算 total",
              ops=[Operation(code="total = calculate_total(items)", line=1, call="calculate_total", assigns="total")])
    assert text_drift(s) == []


def test_no_drift_for_chinese_only_text():
    s = _step("步骤1: 计算购物车原始总价",
              ops=[Operation(code="total = calculate_total(items)", line=1, call="calculate_total", assigns="total")])
    assert text_drift(s) == []


def test_drift_populated_by_parse_steps():
    from knowledge_extractor.step_parser import parse_steps
    src = '''
import pytest
def test_x():
    with pytest.step("call compute_revenue here"):
        total = calculate_total([])
'''
    func = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.FunctionDef) and n.name.startswith("test"))
    records = parse_steps(func, "x.py")
    assert records[0]["step"].drift == ["compute_revenue"]
