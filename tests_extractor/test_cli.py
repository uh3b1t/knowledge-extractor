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


def test_cli_skips_unparseable_file(tmp_path):
    bad = tmp_path / "test_bad.py"
    bad.write_text("def broken(:\n", encoding="utf-8")  # syntax error
    good = tmp_path / "test_good.py"
    good.write_text("def test_good():\n    assert 1\n", encoding="utf-8")
    out = tmp_path / "specs"
    rc = main([str(tmp_path), "--out", str(out)])
    assert rc == 0
    assert (out / "test_good.spec.json").exists()   # good file processed
    assert not (out / "test_bad.spec.json").exists()  # bad file skipped
