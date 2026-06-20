import ast
from knowledge_extractor.step_parser import parse_steps


def _func(name):
    tree = ast.parse(open(f"tests_extractor/fixtures/{name}", encoding="utf-8").read())
    return next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test"))


def test_step_blocks_extracted():
    records = parse_steps(_func("steps_sample.py"), "steps_sample.py")
    assert len(records) == 2
    s1 = records[0]["step"]
    assert s1.index == 1
    assert "算总价" in s1.text
    assert s1.anchor == "steps_sample.py:7"   # first `with pytest.step` is on line 7
    assert len(s1.operations) == 1
    assert s1.operations[0].call == "calculate_total"
    assert s1.operations[0].assigns == "total"
    assert len(s1.asserts) == 1
    assert s1.asserts[0].expr == "total > 0"
    assert s1.asserts[0].msg == "总价应大于 0"


def test_step_without_operation():
    s2 = parse_steps(_func("steps_sample.py"), "steps_sample.py")[1]["step"]
    assert s2.operations == []
    assert s2.asserts[0].expr == "total == 250"
