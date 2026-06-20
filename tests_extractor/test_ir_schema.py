import json
from knowledge_extractor.ir_schema import (
    TestFileIR, TestFunction, Step, Operation, Assertion, Parametrize, ParametrizeCase,
)


def test_to_json_roundtrip_shape():
    ir = TestFileIR(
        source="tests/x.py",
        module_docstring={"测试步骤": ["1. do x"]},
        tests=[TestFunction(
            name="test_x",
            steps=[Step(index=1, text="步骤1: x", anchor="tests/x.py:5",
                        operations=[Operation(code="x = f()", line=5, call="f", assigns="x")],
                        asserts=[Assertion(code="assert x", expr="x", line=6,
                                           per_case=[{"id": "a", "folded": True, "unresolved": []}])])],
        )],
    )
    data = json.loads(ir.to_json())
    assert data["source"] == "tests/x.py"
    assert data["tests"][0]["steps"][0]["operations"][0]["call"] == "f"
    assert data["tests"][0]["steps"][0]["asserts"][0]["per_case"][0]["folded"] is True
