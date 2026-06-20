# -*- coding: utf-8 -*-
"""
测试用例: 购物车折扣计算

测试步骤:
    1. 准备购物车数据(商品、数量、单价)
    2. 调用 calculate_total 计算原始总价
    3. 应用满减折扣与会员折扣规则
    4. 校验最终结算金额

样本点:
    - 样本1: 订单 250 元 -> 满 200 减 30
    - 样本2: 订单 150 元 -> 未达满减, 原价
    - 样本3: 订单 500 元 -> 满 200 减 30, 再享会员 9 折

预期结果:
    1. 总价计算准确, 保留两位小数
    2. 满减规则仅当订单 >= 200 时生效
    3. 最终金额 = (总价 - 满减) * 折扣率
"""
import pytest


# ---------- 被测函数 ----------
def calculate_total(items):
    """根据商品清单计算原始总价"""
    return round(sum(item["price"] * item["qty"] for item in items), 2)


def apply_discount(total, is_member=False):
    """应用满减 + 会员折扣"""
    discount = 30 if total >= 200 else 0
    rate = 0.9 if is_member else 1.0
    return round((total - discount) * rate, 2)


# ---------- 测试用例 ----------
class TestCartDiscount:
    @pytest.mark.parametrize(
        ("items", "is_member", "expected"),
        [
            ([{"price": 50, "qty": 5}], False, 220.0),   # 250 -> 250-30
            ([{"price": 50, "qty": 3}], False, 150.0),   # 150 -> 原价
            ([{"price": 100, "qty": 5}], True, 423.0),   # 500 -> (500-30)*0.9
        ],
        ids=["满减生效", "未达满减", "会员叠加折扣"],
    )
    def test_discount(self, items, is_member, expected):
        # 步骤1: 计算购物车原始总价
        with pytest.step("步骤1: 计算购物车原始总价"):
            total = calculate_total(items)
            assert total > 0, f"总价应大于 0, 实际: {total}"

        # 步骤2: 应用满减与折扣规则
        with pytest.step("步骤2: 应用满减与折扣规则"):
            final = apply_discount(total, is_member)
            assert final >= 0

        # 步骤3: 校验最终结算金额是否符合预期
        with pytest.step("步骤3: 校验最终结算金额"):
            assert final == expected, f"期望 {expected}, 实际 {final}"
