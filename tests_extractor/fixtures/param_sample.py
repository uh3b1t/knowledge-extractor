import pytest


class TestX:
    @pytest.mark.parametrize(
        ("items", "is_member", "expected"),
        [
            ([{"price": 50, "qty": 5}], False, 220.0),
            ([{"price": 50, "qty": 3}], False, 150.0),
        ],
        ids=["满减生效", "未达满减"],
    )
    def test_x(self, items, is_member, expected):
        pass
