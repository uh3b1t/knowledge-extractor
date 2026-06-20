import pytest

def calculate_total(items):
    return sum(i["price"] * i["qty"] for i in items)

def test_steps():
    with pytest.step("步骤1: 算总价"):
        total = calculate_total([{"price": 50, "qty": 5}])
        assert total > 0, "总价应大于 0"

    with pytest.step("步骤2: 校验"):
        assert total == 250
