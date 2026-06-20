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
