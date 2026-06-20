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


def test_multiple_functions_and_classes(tmp_path):
    src = '''
import pytest

class TestA:
    def test_one(self):
        with pytest.step("a1"):
            assert 1 == 1

class TestB:
    def test_two(self):
        with pytest.step("b1"):
            assert 2 == 2

def test_three():
    with pytest.step("c1"):
        assert 3 == 3
'''
    f = tmp_path / "multi.py"
    f.write_text(src, encoding="utf-8")
    ir = parse_file(str(f))
    names = sorted(t.name for t in ir.tests)
    assert names == ["test_one", "test_three", "test_two"]
    classes = {t.name: t.class_name for t in ir.tests}
    assert classes["test_one"] == "TestA"
    assert classes["test_two"] == "TestB"
    assert classes["test_three"] is None
