"""Deterministic IR -> spec.md renderer (per-step shape)."""
import re
from pathlib import Path

_STEP_PREFIX = re.compile(r"^步骤\s*\d+\s*[:：]?\s*")


def _clean_msg(msg):
    """Strip f-string / string quoting from an assert message for display."""
    if not msg:
        return msg
    m = msg.strip()
    for pref in ("f'", 'f"', "'", '"'):
        if m.startswith(pref) and m.endswith(pref[-1]) and len(m) >= len(pref) + 1:
            return m[len(pref):-1]
    return m


def render(ir) -> str:
    out = [f"# {Path(ir.source).name} — 测试规格", ""]
    for sec in ("测试步骤", "样本点", "预期结果"):
        items = ir.module_docstring.get(sec, [])
        if items:
            out.append(f"## {sec}")
            for x in items:
                x = x.strip()
                out.append(x if x[:1] in ("-", "*") else f"- {x}")
            out.append("")
    for t in ir.tests:
        out.append(f"## 测试: {t.name}" + (f" （{t.class_name}）" if t.class_name else ""))
        if t.parametrize:
            out.append(f"- 参数: {', '.join(t.parametrize.params)}")
            out.append(f"- 样本: {len(t.parametrize.cases)} 组 — 期望值 {[c.expected for c in t.parametrize.cases]}")
        out.append("")
        for s in t.steps:
            title = _STEP_PREFIX.sub("", s.text.strip()) or s.text
            out.append(f"### [步骤{s.index}] {title}")
            out.append(f"`{s.anchor}`")
            if s.drift:
                out.append(f"> ⚠️ 描述存疑：文字提到但代码里没有的标识符：{', '.join(s.drift)}")
            for op in s.operations:
                tag = f"（调用 `{op.call}`，赋值给 `{op.assigns}`）" if op.call else ""
                out.append(f"- 操作: `{op.code}` {tag}".rstrip())
            for a in s.asserts:
                out.append(f"- 断言: `{a.expr}`" + (f" — {_clean_msg(a.msg)}" if a.msg else ""))
                for pc in a.per_case:
                    if pc["folded"] is None:
                        names = ", ".join(pc["unresolved"]) or "未知"
                        out.append(f"  - {pc['id'] or '?'}: 待推导（依赖 {names}）")
                    else:
                        out.append(f"  - {pc['id'] or '?'}: {pc['folded']}")
            out.append("")
    return "\n".join(out)
