"""Deterministic IR -> spec.md renderer (per-step shape)."""
from pathlib import Path


def render(ir) -> str:
    out = [f"# {Path(ir.source).name} — 测试规格", ""]
    for sec in ("测试步骤", "样本点", "预期结果"):
        items = ir.module_docstring.get(sec, [])
        if items:
            out.append(f"## {sec}")
            out += [f"- {x}" for x in items]
            out.append("")
    for t in ir.tests:
        out.append(f"## 测试: {t.name}" + (f" （{t.class_name}）" if t.class_name else ""))
        if t.parametrize:
            out.append(f"- 参数: {', '.join(t.parametrize.params)}")
            out.append(f"- 样本: {len(t.parametrize.cases)} 组 — 期望值 {[c.expected for c in t.parametrize.cases]}")
        out.append("")
        for s in t.steps:
            out.append(f"### [步骤{s.index}] {s.text}")
            out.append(f"`{s.anchor}`")
            for op in s.operations:
                tag = f"（调用 `{op.call}`，赋值给 `{op.assigns}`）" if op.call else ""
                out.append(f"- 操作: `{op.code}` {tag}".rstrip())
            for a in s.asserts:
                out.append(f"- 断言: `{a.expr}`" + (f" — {a.msg}" if a.msg else ""))
                for pc in a.per_case:
                    if pc["folded"] is None:
                        names = ", ".join(pc["unresolved"]) or "未知"
                        out.append(f"  - {pc['id'] or '?'}: 待推导（依赖 {names}）")
                    else:
                        out.append(f"  - {pc['id'] or '?'}: {pc['folded']}")
            out.append("")
    return "\n".join(out)
