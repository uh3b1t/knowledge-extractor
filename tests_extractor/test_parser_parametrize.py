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
