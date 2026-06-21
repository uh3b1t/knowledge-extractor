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


def test_render_polish():
    ir = parse_file("tests/test_cart_discount.py")
    md = render(ir)
    assert "- -" not in md                          # no double bullets
    assert "[步骤1] 计算购物车原始总价" in md          # no redundant 步骤1: label
    assert "总价应大于 0, 实际: {total}" in md         # f-string msg cleaned
    assert "tests/test_cart_discount.py:50" in md     # forward-slash anchor


def test_render_drift_flag():
    from knowledge_extractor.ir_schema import TestFileIR, TestFunction, Step
    ir = TestFileIR(source="x.py", tests=[TestFunction(name="t", steps=[
        Step(index=1, text="call compute_revenue", anchor="x.py:1", drift=["compute_revenue"])])])
    md = render(ir)
    assert "描述存疑" in md
    assert "compute_revenue" in md
