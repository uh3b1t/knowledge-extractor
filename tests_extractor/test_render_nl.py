from knowledge_extractor.render_nl import is_grounded, identifier_set, step_hash


def test_identifier_set_from_ir_step():
    from knowledge_extractor.ir_schema import Step, Operation, Assertion
    s = Step(index=1, text="x", anchor="f.py:1",
             operations=[Operation(code="total = calculate_total(items)", line=1, call="calculate_total", assigns="total")],
             asserts=[Assertion(code="assert total > 0", expr="total > 0", line=2)])
    ids = identifier_set(s)
    assert {"total", "calculate_total", "items"} <= ids


def test_grounded_accepts_known_ids():
    assert is_grounded("调用 calculate_total 把 items 算成 total", {"calculate_total", "items", "total"}) is True


def test_grounded_rejects_hallucinated_fn():
    assert is_grounded("调用 compute_revenue 计算", {"calculate_total", "items"}) is False


def test_step_hash_stable():
    from knowledge_extractor.ir_schema import Step
    s = Step(index=1, text="x", anchor="f.py:1")
    assert step_hash(s) == step_hash(s)


def test_enrich_accepts_grounded_and_caches(tmp_path):
    from knowledge_extractor.step_parser import parse_file
    from knowledge_extractor.render_nl import enrich
    ir = parse_file("tests/test_cart_discount.py")

    def fake_llm(prompt):
        return "按商品清单调用 calculate_total 算出 total"

    enrich(ir, out=tmp_path, stem="t", llm=fake_llm)
    # step1's allowed set includes calculate_total + total -> grounded -> accepted
    assert ir.tests[0].steps[0].nl is not None
    assert ir.tests[0].steps[0].nl["text"] == "按商品清单调用 calculate_total 算出 total"
    assert (tmp_path / "t.nl.cache.json").exists()
