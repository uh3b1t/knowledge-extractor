import json
from knowledge_extractor.cli import main


def test_cli_writes_specs(tmp_path):
    out = tmp_path / "specs"
    rc = main(["tests/test_cart_discount.py", "--out", str(out)])
    assert rc == 0
    assert (out / "test_cart_discount.spec.json").exists()
    assert (out / "test_cart_discount.spec.md").exists()
    data = json.loads((out / "test_cart_discount.spec.json").read_text(encoding="utf-8"))
    assert data["tests"][0]["name"] == "test_discount"
