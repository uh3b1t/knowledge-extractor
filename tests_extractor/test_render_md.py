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
