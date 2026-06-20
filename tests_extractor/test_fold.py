import ast
from knowledge_extractor.fold import fold, collect_unresolved


def expr(s):
    return ast.parse(s, mode="eval").body


def test_literal_and_arith():
    assert fold(expr("50 * 5"), {}) == 250
    assert fold(expr("1 + 2 * 3"), {}) == 7


def test_dict_and_subscript():
    assert fold(expr('{"price": 50, "qty": 5}'), {}) == {"price": 50, "qty": 5}
    env = {"item": {"price": 50, "qty": 5}}
    assert fold(expr('item["price"] * item["qty"]'), env) == 250


def test_compare_and_bool():
    assert fold(expr("200 >= 200"), {}) is True
    assert fold(expr("1 == 1 and 2 > 1"), {}) is True


def test_call_and_attribute_unresolved():
    assert fold(expr("calculate_total(items)"), {}) is None
    assert fold(expr("obj.attr"), {}) is None


def test_zero_division_safe():
    assert fold(expr("1 / 0"), {}) is None


def test_unresolved_names():
    assert collect_unresolved(expr("total > 0"), {}) == ["total"]
    assert collect_unresolved(expr("final == expected"), {"expected": 220.0}) == ["final"]
    assert collect_unresolved(expr("is_member == False"), {"is_member": False}) == []


def test_boolop_short_circuit():
    assert fold(expr("False and 1"), {}) is False      # and short-circuits on falsy
    assert fold(expr("0 and 1"), {}) is False
    assert fold(expr("True or 0"), {}) is True         # or short-circuits on truthy
    assert fold(expr("1 or 0"), {}) is True
    assert fold(expr("1 and 1"), {}) is True           # all truthy and -> True
    assert fold(expr("0 or 0"), {}) is False           # all falsy or -> False
