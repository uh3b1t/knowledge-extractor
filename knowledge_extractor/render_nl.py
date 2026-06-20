"""Approach B (optional): LLM natural-language phrasing, grounded in IR facts + hash-cached.

The grounding validator is the hard gate: any latin identifier token in the LLM output
must already exist in the step's IR facts, or the output is rejected (nl stays None,
falling back to the code-level field). The LLM can rephrase; it can never invent names."""
import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path

_TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def identifier_set(step) -> set:
    """All identifiers the LLM is allowed to reference for this step."""
    ids = set()
    for op in step.operations:
        if op.call:
            ids.add(op.call)
        if op.assigns:
            ids.add(op.assigns)
        ids.update(_TOKEN.findall(op.code))
    for a in step.asserts:
        ids.update(_TOKEN.findall(a.expr))
        if a.msg:
            ids.update(_TOKEN.findall(a.msg))
    ids.discard("assert")
    return ids


def is_grounded(text: str, allowed: set) -> bool:
    """True iff every latin identifier token in `text` exists in `allowed`."""
    for tok in _TOKEN.findall(text):
        if tok not in allowed:
            return False
    return True


def step_hash(step) -> str:
    return hashlib.sha256(repr(asdict(step)).encode("utf-8")).hexdigest()


def enrich(ir, out, stem: str, llm=lambda prompt: ""):
    """Fill step.nl with grounded business prose. `llm` is callable(prompt)->str.
    Cached per step by content hash in out/<stem>.nl.cache.json. Ungrounded/empty
    output leaves nl=None (falls back to code-level, never corrupts facts)."""
    out = Path(out)
    cache_path = out / f"{stem}.nl.cache.json"
    cache = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
    for t in ir.tests:
        for s in t.steps:
            allowed = identifier_set(s)
            h = step_hash(s)
            if h in cache and is_grounded(cache[h], allowed):
                s.nl = {"text": cache[h]}
                continue
            text = (llm(_prompt(s)) or "").strip()
            if text and is_grounded(text, allowed):
                s.nl = {"text": text}
                cache[h] = text
            # else: leave nl=None
    cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")


def _prompt(step) -> str:
    ops = "; ".join(o.code for o in step.operations) or "(无操作)"
    asserts = "; ".join(a.expr for a in step.asserts) or "(无断言)"
    return (f"用一句中文概括这个测试步骤的业务含义，只能使用下列标识符："
            f"{sorted(identifier_set(step))}。步骤名：{step.text}。"
            f"操作：{ops}。断言：{asserts}。")
